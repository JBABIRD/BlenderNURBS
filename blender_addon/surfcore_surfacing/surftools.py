# SPDX-License-Identifier: GPL-3.0-or-later
"""Surface creation from curves, with history: Extrude, Revolve, Skin, Square.

Pick the curves (Pick Object / Pick Curves), then run the tool. The new surface keeps a
link to its curves (obj["sc_build"]): edit a curve and the surface follows, as with
Alias' construction history. Options can be changed afterwards in the redo panel.

Alias defaults (read in Alias 2027): Revolve Freeform, not periodic, 360 degrees, degree 5,
1 span, axis X through the curve's pivot; Square degree 3 x 3; Skin from two or more curves.
"""
import hashlib
import json
import math
import re

import bpy
from . import dense, editbuild, filletcheck, handchange
from .chainrun import chain_props, draw_props
from .filletflow import FlowOptions, core_args, for_core, noted
from .borders import scene_ray_cast      # also meets surfaces drawn as their border
from .nametable import object_named, objects_by_name, with_keys
from .tips import tip
import numpy as np
from bpy.props import EnumProperty, FloatProperty, FloatVectorProperty, IntProperty

BUILD_KEY = "sc_build"
_pick_order = []          # object names in the order they were picked (for Skin)
_pick_where = {}          # curve name -> world point where it was last picked (Trim keeps that part)
_keep_extra = {}          # curve name -> [world points]: Curve & COS Trim's extra keep indicators (Shift+click)


def toggle_keep_point(context, ob, mouse, radius_px=12.0):
    """Curve & COS Trim (Alias: Shift+click on a picked curve drops another keep indicator, Shift+click on one
    removes it): add the clicked point of the curve as a keep point, or remove the one near the click. True when the
    click was on the curve."""
    from . import viewmath as view3d_utils
    from .curves import pick_curve
    try:
        hit = pick_curve(context, context.region, context.region_data, mouse)
    except (AttributeError, ValueError, ReferenceError):
        return False
    if hit is None or hit[0] != ob:
        return False
    pts = _keep_extra.setdefault(ob.name, [])
    for i, p in enumerate(list(pts) + ([_pick_where[ob.name]] if ob.name in _pick_where else [])):
        s = view3d_utils.location_3d_to_region_2d(context.region, context.region_data, p)
        if s is not None and (s - __import__("mathutils").Vector(mouse)).length <= radius_px:
            if i < len(pts):
                del pts[i]
            elif pts:                       # the main indicator: the next extra one takes its place
                _pick_where[ob.name] = pts.pop(0)
            else:                           # the only indicator: Shift+click un-picks the curve
                return False
            return True
    pts.append(tuple(hit[2]))
    return True


def note_pick_point(context, ob, mouse):
    """Remember where on a curve or a surface the pick click was (world point), or forget it. Surfaces:
    Duplicate Curve takes the isoparm through that point (as Alias)."""
    from . import is_surface, viewmath
    from .curves import is_sc_curve, pick_curve
    if viewmath.stretched(context.region) is not None:      # (Set Non Proportional View)
        from .nonprop import place_on
        _pick_where.pop(ob.name, None)
        p = place_on(context, ob.name, mouse)
        if p is not None:
            _pick_where[ob.name] = p
        return
    if is_surface(ob):
        _pick_where.pop(ob.name, None)
        try:
            from . import viewmath as view3d_utils
            from .picking import owner
            region, rv3d = context.region, context.region_data
            org = view3d_utils.region_2d_to_origin_3d(region, rv3d, mouse)
            vec = view3d_utils.region_2d_to_vector_3d(region, rv3d, mouse)
            hit, loc, _n, _i, hob, _m = scene_ray_cast(context, context.evaluated_depsgraph_get(), org, vec)
        except (AttributeError, ValueError, ReferenceError, TypeError):
            return
        if hit and owner(hob.original if hasattr(hob, "original") else hob) == ob:
            _pick_where[ob.name] = tuple(loc)
        return
    if not is_sc_curve(ob):
        return
    _pick_where.pop(ob.name, None)
    try:
        hit = pick_curve(context, context.region, context.region_data, mouse)
    except (AttributeError, ValueError, ReferenceError):
        return
    if hit is not None and hit[0] == ob:
        _pick_where[ob.name] = hit[2]


def note_picked(obs):
    note_keys([o.name for o in obs])


def note_keys(keys):
    keys = list(dict.fromkeys(reversed(list(keys))))[:64][::-1]    # only the last 64 count (whole groups picked)
    for k in keys:
        if k in _pick_order:
            _pick_order.remove(k)
        _pick_order.append(k)
    anew = NEW in _pick_order
    del _pick_order[:-64]
    if anew and NEW not in _pick_order:
        _pick_order.insert(0, NEW)


NEW = "\n"                # in the pick order: from here on it was picked anew (a click that replaces the picks, a tool that is done)


def note_new():
    note_keys([NEW])


def ordered(keys):
    """The picked `keys` in pick order as a tool's record keeps them: with the place where picking began anew."""
    order = {k: i for i, k in enumerate(_pick_order)}
    at = order.get(NEW, -1)
    keys = sorted(keys, key=lambda k: order.get(k, -1))
    old = [k for k in keys if order.get(k, -1) < at]
    return [*old, NEW, *keys[len(old):]]


def _input_curves(context):
    from . import is_curve
    sel = [o for o in context.selected_objects if is_curve(o) and not o.get("sc_display")]
    order = {n: i for i, n in enumerate(_pick_order)}
    return sorted(sel, key=lambda o: order.get(o.name, -1))


def curve_world(ob):
    from . import curve_segments_world
    from .curves import curve_tuple, is_sc_curve
    if is_sc_curve(ob):
        return curve_tuple(ob, world=True)
    segs = curve_segments_world(ob)
    if len(segs) != 1:
        raise ValueError(f"{ob.name}: use a single NURBS curve")
    return segs[0]


def rail_input_curve(it):
    """World curve of a Rail input: ["C", curve name] or ["E", surface name, edge]."""
    if it[0] == "E":
        from .trimedge import curve
        return curve(it[1], it[2])
    o = object_named(it[1])
    if o is None:
        raise ValueError(f"input curve {it[1]} is missing")
    return curve_world(o)


RAIL_BOUNDS = ("cont_gen_start", "cont_gen_end", "cont_rail1", "cont_rail2")


def rail_continuity(sc, S, curves, spec):
    """Boundaries of a rail surface made G1 / G2 to the surfaces whose natural edges they lie on (Alias'
    continuity at the generation and rail boundaries; G0 = position, the default). The rail surface's
    edge for each input is found by distance; the Align core does the rows. Boundaries set to "POSITION" (Position Kept) keep their
    place; "G0" (G0 Position) goes off its curve where it does not start in the tangent plane of a G1 / G2 boundary beside it (`meet`)."""
    nb = spec.get("neighbours") or {}
    notes = []
    nprof = spec.get("profiles", 1)
    segs = spec.get("segments") or {}
    # which input is which boundary: generation start, generation end (2 generation curves), rails
    roles = {"cont_gen_start": 0, "cont_rail1": nprof}
    if nprof >= 2:
        roles["cont_gen_end"] = nprof - 1      # the last generation curve
    if len(curves) - nprof >= 2:
        roles["cont_rail2"] = nprof + 1
    S0, want, sides, masters, medges = S, {}, {}, {}, {}
    for key in RAIL_BOUNDS:
        level = spec.get(key, "G0")
        if level in ("G0", "POSITION") or key not in roles:
            continue
        k = roles[key]
        n = nb.get(str(k))
        if not n and level not in ("IMPLIED", "IMPLIED_CURV"):
            notes.append(f"{key[5:].replace('_', ' ')}: {level} needs a surface edge as input (Pick > Edge)")
            continue
        se = edge_along(sc, S, curves[k])
        try:
            if level in ("IMPLIED", "IMPLIED_CURV"):
                m, me = implied_master(sc, curves[k], S, se)
                want[key], sides[key], masters[key], medges[key] = "G1", se, m, me
                S = snap_knots(sc.align_surface(m, me, S, se, "G1", 1.0)[0])
            else:
                from .surfedit import polynomial_surface
                from .surfopts import angle_goal, surface_part, tangent_angle
                from .trimedge import is_trim, leaning, side
                m, me = side(*n, lean=leaning(S, se) if is_trim(n[1]) and level != "ANGLE" else None)
                M = polynomial_surface(m)
                if str(k) in segs:              # Curve Segments: the neighbour along the used part of its edge
                    M = surface_part(sc, M, me, *segs[str(k)])
                want[key], sides[key], masters[key], medges[key] = level, se, snap_knots(M), me
                if level == "ANGLE":
                    S = tangent_angle(sc, S, se, M, angle_goal(sc, S, se, M))
                elif key in (spec.get("colinear_off") or ()) and level in ("G1", "G2"):
                    from .surfopts import skew_align    # Colinear off: the isoparms need not line up with the neighbour's
                    S, cnote = skew_align(sc, M, me, S, se, level, int(spec.get("max_new_spans", 10)), bool(spec.get("insert_mid", False)))
                    if cnote:
                        notes.append(f"{key[5:].replace('_', ' ')}: {cnote}")
                else:
                    S, _b, _far = sc.align_surface(M, me, S, se, level, 1.0)
        except ValueError as e:
            notes.append(f"{key[5:].replace('_', ' ')}: " + ("Implied Tangent: " if level.startswith("IMPLIED") else "") + str(e))
    held = [edge_along(sc, S0, curves[k]) for key, k in roles.items() if spec.get(key) == "POSITION"]
    if held and want:
        from .edges import edge_curve
        from .units import mm_per_unit
        if any(held_row(S, se, edge_curve(S0, se))[1] * mm_per_unit() > HOLD_TOL_MM for se in held):
            sp = {**spec, "max_new_spans": 0} if spec.get("explicit") else {"insert_mid": False, **spec}
            S, more = meet(sc, S0, want, sides, masters, medges, sp, {x: nb[str(roles[x])] for x in want if str(roles[x]) in nb and str(roles[x]) not in segs},
                           {x: x for x in want}, {x: x[5:].replace("_", " ") for x in want}, held)
            return S, "; ".join(notes + more)
    for key in want if len(want) > 1 else ():       # (each is laid on its surface after the other: a later one can turn an earlier one)
        off = max(_edge_angles(sc, S, sides[key], masters[key])[1][1:-1]) if want[key] in ("G1", "G2") else 0.0
        name = key[5:].replace("_", " ")
        if off > SQUARE_G1_TOL and not any(n.startswith(name) for n in notes):
            notes.append(f"{name}: {want[key]} not reached beside the other boundaries ({off:.3g} deg)")
    return S, "; ".join(notes)


def edge_along(sc, S, crv):
    """The natural edge of S that runs along the curve crv (by distance)."""
    from .edges import EDGES, edge_curve
    a, b = crv[1][crv[0]], crv[1][-crv[0] - 1]
    pts = [np.array(sc.curve_eval(crv, a + (b - a) * t / 6.0, 0)[0]) for t in range(7)]

    def gap(e):
        ec = edge_curve(S, e)
        return max(float(np.linalg.norm(np.array(sc.curve_closest(ec, tuple(p))[1]) - p)) for p in pts)
    return min(EDGES, key=gap)


CONT_ITEMS = [("G0", "G0 Position", ""), ("G1", "G1 Tangent", ""), ("G2", "G2 Curvature", ""),
              ("IMPLIED", "Implied Tangent", "Tangent to the plane at right angles to the boundary curve's own "
                                             "plane (Alias: for a centre line on a symmetry plane, the mirrored "
                                             "half then joins smoothly); the curve must be planar"),
              ("IMPLIED_CURV", "Implied Curvature", "Curvature with the mirrored half: what meets its mirror image at right "
                                                    "angles has the same curvature on both sides, so this is Implied Tangent"),
              ("ANGLE", "Tangent Angle", "An angle to the surface whose edge it is: taken from the other boundaries at both ends "
                                         "of the edge, blended between (0 at both ends is G1 Tangent)")]
# Alias 2027.1 (alias_check/BOUNDARY_FREE_2027.md): Square has Free Boundary (the default: it moves where another edge's continuity needs it) and
# G0 Position (it stays). Rail has G0 Position only, its default, and that moves as Square's free one; the one that stays is Surfcore's own there.
# The identifier of what moves is G0 in both, so that older files, metadata and scripts mean the same.
BOUND_ITEMS = [("G0", "Free Boundary", "The edge may move where another edge's continuity needs it (Alias' default)"),
               ("POSITION", "G0 Position", "The edge is kept exactly like the boundary curve. Where that curve does not start in the "
                                           "tangent plane of a neighbouring G1 / G2 edge, that edge misses its continuity at the corner")] \
    + CONT_ITEMS[1:]
RAIL_ITEMS = [("G0", "G0 Position", "Position only. The edge may move where a G1 / G2 edge beside it needs it (as Alias; its default)"),
              ("POSITION", "Position Kept", "The edge is kept exactly on its curve (Surfcore's own, not in Alias). Where the curve does not start in the "
                                            "tangent plane of a neighbouring G1 / G2 edge, that edge misses its continuity at the corner")] \
    + CONT_ITEMS[1:]
HOLD_TOL_MM = 0.001             # Rail: a boundary at Position Kept that G1 / G2 beside it moves by less counts as kept
PLANAR_TOL_MM = 0.01            # Alias' position tolerance: how far a boundary may leave its plane
PLANAR_TOL_ANGLE = 1.0          # degrees: what Alias 2027.1's Set Planar still takes for flat (curve_warp)
PLANAR_SAME = (0.002, 1.0)      # degrees: loops of one plane in it: turned (Alias: 0.003 makes two), and the line between their first points off
#                                 the plane (Alias: 0.9993 one, 1.0128 two)
PLANAR_OPEN_MM = 0.0005         # how far open curves that meet may leave their common plane (Alias: an error at 0.0009, the least tried)
COLINEAR_TIP = ("G1 / G2: the new surface's isoparms line up with the adjacent surface's (as Align with Skews off). Off: they keep their own "
                "direction across, only tangent (and curvature) are matched. Surfcore keeps on as default, its behaviour before the "
                "option existed (Alias' stored default is off)")


def implied_master(sc, crv, S, se):
    """Alias' Implied Tangent: a virtual master for Align, the boundary curve extruded at right angles to its
    own plane, on the side away from S (so S continues it). Returns (master SurfT, master edge "U0");
    ValueError when the curve is straight or not planar."""
    from .units import mm_per_unit
    deg, kn, cps, w = crv
    P = np.asarray(cps, dtype=np.float64)
    c = P.mean(axis=0)
    _u, sv, vt = np.linalg.svd(P - c)
    size = float(np.linalg.norm(P.max(axis=0) - P.min(axis=0)))
    if len(P) < 3 or sv[1] <= 1e-9 * max(size, 1e-300) * len(P) ** 0.5:
        raise ValueError("a straight boundary has no plane of its own")
    n = vt[2]
    dev = float(np.max(np.abs((P - c) @ n)))
    if dev * mm_per_unit() > PLANAR_TOL_MM:
        raise ValueError(f"the boundary is not planar ({dev * mm_per_unit():.3g} mm off its plane)")
    # S's interior side at that edge: its second CV row against the edge row
    du, dv, _ku, _kv, nu, nv, sp, _sw = S
    G = np.asarray(sp, dtype=np.float64).reshape(nu, nv, 3)
    inner = {"U0": G[1] - G[0], "U1": G[-2] - G[-1], "V0": G[:, 1] - G[:, 0], "V1": G[:, -2] - G[:, -1]}[se]
    side = 1.0 if float(np.sum(inner @ n)) >= 0.0 else -1.0
    off = P - side * n * max(size, 1e-9)
    pts = [tuple(map(float, q)) for q in np.vstack([P, off])]
    ww = None if w is None else [float(x) for x in w] * 2
    return (1, deg, [0.0, 0.0, 1.0, 1.0], [float(x) for x in kn], 2, len(P), pts, ww), "U0"


SQUARE_BOUNDS = ("cont_b1", "cont_b2", "cont_b3", "cont_b4")
SQUARE_G1_TOL = 0.1             # degrees (Alias' construction tolerance, angle)
SQUARE_G2_TOL = 0.005           # relative curvature difference


def _edge_angles(sc, S, se, M, n=33):
    """(parameter along the edge, angle in degrees between the normals of S and M) at n points of S's edge."""
    du, dv, ku, kv = S[:4]
    if se in ("U0", "U1"):
        u = ku[du] if se == "U0" else ku[-du - 1]
        ts = np.linspace(kv[dv], kv[-dv - 1], n)
        uvs = [(float(u), float(t)) for t in ts]
    else:
        v = kv[dv] if se == "V0" else kv[-dv - 1]
        ts = np.linspace(ku[du], ku[-du - 1], n)
        uvs = [(float(t), float(v)) for t in ts]
    P, N = sc.surface_eval(S, uvs)
    mu = [sc.surface_closest(M, tuple(p))[:2] for p in P]
    _q, NM = sc.surface_eval(M, [(float(a), float(b)) for a, b in mu])
    ang = [math.degrees(math.acos(min(1.0, abs(float(np.dot(a, b)))))) for a, b in zip(N, NM)]
    return ts, ang


def snap_knots(S, rel=1e-9):
    """S with knots closer than rel * the domain length made equal (Align's reparametrization leaves ends
    such as 1.0, 1.0000000000000002 that the next Align takes for an unclamped joint)."""
    out = list(S)
    for i in (2, 3):
        kn = [float(x) for x in S[i]]
        tol = rel * max(abs(kn[-1] - kn[0]), 1e-300)
        for j in range(1, len(kn)):
            if abs(kn[j] - kn[j - 1]) <= tol:
                kn[j] = kn[j - 1]
        out[i] = kn
    return tuple(out)


SQUARE_BLEND_RANGE = (0.17, 0.83)       # Alias: the Boundary Blend values effectively range over these


def _hermite(x):
    """Cubic Hermite basis at x: (value at 0, value at 1, tangent at 0, tangent at 1)."""
    x = np.asarray(x, dtype=np.float64)
    x2, x3 = x * x, x * x * x
    return np.array([2 * x3 - 3 * x2 + 1, -2 * x3 + 3 * x2, x3 - 2 * x2 + x, x3 - x2])


def _blend_map(b):
    """The blend parameter for a Boundary Blend value b: f(0) = 0, f(1) = 1, f(b) = 1/2 (the point of equal
    influence of the two opposite boundaries). Returns (f, f'(0), f'(1))."""
    b = min(max(float(b), SQUARE_BLEND_RANGE[0]), SQUARE_BLEND_RANGE[1])
    c = (2.0 * b - 1.0) / (1.0 - b)
    return (lambda t: t / (c * (1.0 - t) + 1.0)), 1.0 / (c + 1.0), c + 1.0


def _greville01(kn, p, n):
    kn = np.asarray(kn, dtype=np.float64)
    g = np.array([kn[i + 1:i + p + 1].mean() for i in range(n)])
    return (g - kn[p]) / max(kn[-p - 1] - kn[p], 1e-300)


def _square_nearest(sc, curves, min_degree, S, gap):
    """Square's four boundaries in the order in which their ends lie nearest: with a boundary of no length (three sides and a surface's point) more than
    one curve starts at that point, and the core takes the first. (surface, corner gap); S and gap as they are where no other order is better."""
    from itertools import permutations
    size = max(float(np.linalg.norm(np.ptp(np.array(c[2], dtype=np.float64), axis=0))) for c in curves)
    if gap <= 1e-6 * size:
        return S, gap
    for p in list(permutations((1, 2, 3)))[1:]:
        try:
            other, g = sc.surface_square([curves[0], *(curves[i] for i in p)], min_degree)
        except ValueError:
            continue
        if g < 0.5 * gap:
            S, gap = other, g
    return S, gap


def _square_pair(sc, S, curves):
    """Boundary 1 and the first of the two boundaries beside it (2 when they are picked round the hole) as edges of S"""
    es = [edge_along(sc, S, c) for c in curves]
    return es[0], next((e for e in es[1:] if e[0] != es[0][0]), "U0" if es[0][0] == "V" else "V0")


def square_blend(sc, S, curves, spec, masters):
    """Square's Blend Type (Alias 2027 help): the interior CVs from the four boundaries by a Coons patch
    (the Boolean sum of the lofts between opposite boundaries) on the Greville points. Linear: straight
    lofts, from the boundary curves only. Cubic: Hermite lofts that leave each boundary with a continuity
    (masters: {boundary index: (master, master edge)}) along the master's surface, at right angles to the
    boundary, with the chord across as length (free boundaries: the chord, so Cubic = Linear there). The
    1-3 / 2-4 Boundary Blend values move the point of equal influence of opposite boundaries (0.5: the
    middle); the 1-3 / 2-4 Influence values (Cubic only) weight the loft between those boundaries (2-4 at 0:
    the surface blends between 1 and 3). The boundary CVs are kept. With "rule": "ALIAS2027" the patch comes blended (squarerule.coons)
    and only a Cubic with other continuities than G1 is built here."""
    cubic = spec.get("blend_type", "LINEAR") == "CUBIC"
    from .squarerule import covers
    if covers(S, spec, {}) and not (cubic and masters):
        return S
    b13, b24 = spec.get("blend_13", 0.5), spec.get("blend_24", 0.5)
    i13, i24 = (spec.get("influence_13", 1.0), spec.get("influence_24", 1.0)) if cubic else (1.0, 1.0)
    if b13 == 0.5 and b24 == 0.5 and i13 == 1.0 and i24 == 1.0 and not (cubic and masters):
        return S
    du, dv, ku, kv, nu, nv, sp, sw = S
    if sw is not None and any(abs(x - 1.0) > 1e-12 for x in sw):
        return S
    if nu < 3 or nv < 3 or len(curves) != 4:
        return S
    sides = {k: edge_along(sc, S, curves[k]) for k in range(4)}
    e1 = sides[0]
    other = sorted(k for k in range(1, 4) if sides[k][0] != e1[0])
    if len(other) != 2:
        return S
    e2 = sides[other[0]]
    # (blend value, influence) per direction s (along u: between U0 and U1) and t (between V0 and V1)
    bu, iu = (b13, i13) if e1[0] == "U" else (b24, i24)
    bv, iv = (b24, i24) if e1[0] == "U" else (b13, i13)
    first_u = e1 if e1[0] == "U" else e2            # the boundary the blend value is measured from
    first_v = e1 if e1[0] == "V" else e2
    if first_u == "U1":
        bu = 1.0 - bu
    if first_v == "V1":
        bv = 1.0 - bv
    fu, fu0, fu1 = _blend_map(bu)
    fv, fv0, fv1 = _blend_map(bv)
    G = np.asarray(sp, dtype=np.float64).reshape(nu, nv, 3)
    gu, gv = _greville01(ku, du, nu), _greville01(kv, dv, nv)
    B, T, L, R = G[:, 0], G[:, -1], G[0, :], G[-1, :]
    Bx, Tx = T - B, T - B                       # d/dt at the bottom / top, in the blend parameter
    Lx, Rx = R - L, R - L
    if cubic:
        u0, u1, v0, v1 = ku[du], ku[-du - 1], kv[dv], kv[-dv - 1]
        for k, (M, me) in masters.items():
            se = sides[k]
            if se[0] == "U":
                uvs = [(u0 if se == "U0" else u1, v0 + (v1 - v0) * t) for t in gv]
                chord = np.linalg.norm(R - L, axis=1)
            else:
                uvs = [(u0 + (u1 - u0) * s, v0 if se == "V0" else v1) for s in gu]
                chord = np.linalg.norm(T - B, axis=1)
            P = sc.surface_eval(S, [(float(a), float(b)) for a, b in uvs])[0]
            tans = []
            for idx, p in enumerate(P):
                mu, mv, _d = sc.surface_closest(M, tuple(p))
                D = sc.surface_derivs(M, mu, mv, 1)
                su, sv = np.array(D[1][0]), np.array(D[0][1])
                out = {"U0": -su, "U1": su, "V0": -sv, "V1": sv}[me]
                nrm = np.cross(su, sv)
                # our boundary's direction there, from the neighbouring CVs of that edge row
                row = G[0 if se == "U0" else -1, :] if se[0] == "U" else G[:, 0 if se == "V0" else -1]
                a, b = max(idx - 1, 0), min(idx + 1, len(row) - 1)
                tb = row[b] - row[a]
                d = np.cross(nrm, tb)
                if np.linalg.norm(d) < 1e-300 or np.linalg.norm(nrm) < 1e-300:
                    d = out
                if np.dot(d, out) < 0:
                    d = -d
                tans.append(d / max(np.linalg.norm(d), 1e-300) * chord[idx])
            tans = np.array(tans)
            if se == "V0":
                Bx = tans / fv0
            elif se == "V1":
                Tx = -tans / fv1
            elif se == "U0":
                Lx = tans / fu0
            else:
                Rx = -tans / fu1
    hs = _hermite([fu(s) for s in gu])          # (4, nu)
    ht = _hermite([fv(t) for t in gv])          # (4, nv)
    Pv = np.einsum("bj,bid->ijd", ht, np.stack([B, T, Bx, Tx]))
    Pu = np.einsum("ai,ajd->ijd", hs, np.stack([L, R, Lx, Rx]))
    tw = [[0.5 * ((Bx[-1] - Bx[0]) + (Lx[-1] - Lx[0])), 0.5 * ((Tx[-1] - Tx[0]) + (Lx[-1] - Lx[0]))],
          [0.5 * ((Bx[-1] - Bx[0]) + (Rx[-1] - Rx[0])), 0.5 * ((Tx[-1] - Tx[0]) + (Rx[-1] - Rx[0]))]]
    Q = np.array([[G[0, 0], G[0, -1], Bx[0], Tx[0]],
                  [G[-1, 0], G[-1, -1], Bx[-1], Tx[-1]],
                  [Lx[0], Lx[-1], tw[0][0], tw[0][1]],
                  [Rx[0], Rx[-1], tw[1][0], tw[1][1]]])
    Puv = np.einsum("ai,bj,abd->ijd", hs, ht, Q)
    X = Puv + iv * (Pv - Puv) + iu * (Pu - Puv)
    G2 = G.copy()
    G2[1:-1, 1:-1] = X[1:-1, 1:-1]
    return (du, dv, ku, kv, nu, nv, [tuple(map(float, q)) for q in G2.reshape(-1, 3)], sw)


def _edge_uv_line(M, me, n=65):
    """The master's natural edge me as a (u, v) polyline (for Align to a curve on it)."""
    du, dv, ku, kv = M[:4]
    u0, u1, v0, v1 = ku[du], ku[-du - 1], kv[dv], kv[-dv - 1]
    ts = np.linspace(0.0, 1.0, n)
    if me[0] == "U":
        u = u0 if me == "U0" else u1
        return [(float(u), float(v0 + (v1 - v0) * t)) for t in ts]
    v = v0 if me == "V0" else v1
    return [(float(u0 + (u1 - u0) * t), float(v)) for t in ts]


def square_continuity(sc, S0, curves, spec):
    """Square's boundary continuity (Alias: per boundary, G1 / G2 to the surface whose edge it is). Every
    boundary is aligned in turn (the Align core); where two aligned boundaries meet they share CVs, so the
    result is checked along each and, as Alias' Insert at Midpoint, a knot goes into the middle of the span
    with the largest deviation and the alignment is redone, up to Max. New Spans per edge. A boundary set to G0 Position
    is put back on its curve each time (`meet`), a free one may move. Returns (surface, notes)."""
    from .trimedge import is_trim, leaning, side
    nb = spec.get("neighbours") or {}
    want, notes = {}, []
    for k, key in enumerate(SQUARE_BOUNDS):
        level = spec.get(key, "G0")
        if level in ("G0", "POSITION") or k >= len(curves):
            continue
        if level not in ("IMPLIED", "IMPLIED_CURV") and not nb.get(str(k)):
            notes.append(f"boundary {k + 1}: {level} needs a surface edge as input (Pick > Edge)")
            continue
        want[k] = level
    if not want:
        return square_blend(sc, S0, curves, spec, {}), notes
    sides = {k: edge_along(sc, S0, curves[k]) for k in want}
    masters, medges = {}, {}
    for k in list(want):
        try:
            if want[k] in ("IMPLIED", "IMPLIED_CURV"):
                masters[k], medges[k] = implied_master(sc, curves[k], S0, sides[k])
                want[k] = "G1"
            else:
                from .surfedit import polynomial_surface
                m, medges[k] = side(*nb[str(k)], lean=leaning(S0, sides[k]) if is_trim(nb[str(k)][1]) else None)
                masters[k] = snap_knots(polynomial_surface(m))
        except ValueError as e:
            notes.append(f"boundary {k + 1}: Implied Tangent: {e}")
            del want[k]
    from . import squarerule
    if want and squarerule.covers(S0, spec, {k: spec.get(SQUARE_BOUNDS[k]) for k in want}):      # (Implied Tangent: as before)
        both = _square_pair(sc, S0, curves)
        levels = {sides[k]: spec.get(SQUARE_BOUNDS[k]) for k in want}
        if "G2" in levels.values():
            S, left = squarerule.curvature(sc, S0, both, {sides[k]: (masters[k], medges[k]) for k in want}, levels, spec)
            new = int(spec.get("max_new_spans", squarerule.MAX_NEW))
            how = f"in {new} new spans" if new else "with these spans"
            for k in want:
                ang, rel = left[sides[k]]
                if ang > SQUARE_G1_TOL:
                    notes.append(f"boundary {k + 1}: {want[k]} not reached {how} ({ang:.3g} deg)")
                elif rel > squarerule.CTOL:
                    notes.append(f"boundary {k + 1}: G2 not reached {how} (curvature {100.0 * rel:.3g} %)")
            return S, notes
        off = spec.get("colinear_off") or ()
        S, left = squarerule.tangent(sc, S0, both, {sides[k]: (masters[k], medges[k]) for k in want}, spec,
                                     [sides[k] for k in want if SQUARE_BOUNDS[k] not in off and not spec.get("explicit")])
        new = int(spec.get("max_new_spans", squarerule.MAX_NEW))
        for k in want:
            if left[sides[k]] > SQUARE_G1_TOL:
                notes.append(f"boundary {k + 1}: G1 not reached " + (f"in {new} new spans" if new else "with these spans") + f" ({left[sides[k]]:.3g} deg)" + _held_beside(sc, S0, curves, spec, sides[k], masters[k], medges[k]))
        return S, notes
    S0 = square_blend(sc, S0, curves, spec, {k: (masters[k], medges[k]) for k in want if want[k] != "ANGLE"})
    held = [edge_along(sc, S0, curves[k]) for k, key in enumerate(SQUARE_BOUNDS) if spec.get(key) == "POSITION" and k < len(curves)]
    if not want:
        return S0, notes
    reach = lambda sp: meet(sc, S0, want, sides, masters, medges, sp, {k: nb[str(k)] for k in want if str(k) in nb},
                            dict(enumerate(SQUARE_BOUNDS)), {k: f"boundary {k + 1}" for k in want}, held)
    if spec.get("rule") == "ALIAS2027" and "G2" in want.values() and spec.get("colinear_off"):
        # Colinear off leaves the isoparms free, it does not forbid them to line up: with G2 that way comes first, it reaches the curvature with few
        # spans; the free way can miss it between the places looked at
        S, more = reach({a: b for a, b in spec.items() if a != "colinear_off"})
        if any("not reached" in x for x in more):
            S2, more2 = reach(spec)
            if sum("not reached" in x for x in more2) < sum("not reached" in x for x in more):
                S, more = S2, more2
    else:
        S, more = reach(spec)
    return S, notes + more


def _held_beside(sc, S, curves, spec, se, M, me):
    """What a note adds when a boundary at G0 Position beside the edge `se` of S does not start in the tangent plane of its neighbour M there."""
    from .edges import edge_curve
    out = []
    for k, key in enumerate(SQUARE_BOUNDS[:len(curves)]):
        e = edge_along(sc, S, curves[k])
        if spec.get(key) != "POSITION" or e[0] == se[0]:
            continue
        c = edge_curve(S, e)                        # (its end at the edge se)
        t = c[1][c[0]] if se[1] == "0" else c[1][-c[0] - 1]
        p, d = (np.array(x, dtype=float) for x in sc.curve_eval(c, float(t), 1)[:2])
        u, v = sc.surface_closest(M, tuple(map(float, p)))[:2]
        D = np.array(sc.surface_derivs(M, u, v, 1), dtype=float)
        n = np.cross(D[1][0], D[0][1])
        off = np.degrees(np.arcsin(min(1.0, abs(float(n @ d)) / max(float(np.linalg.norm(n) * np.linalg.norm(d)), 1e-300))))
        if off > SQUARE_G1_TOL:
            out.append(f"boundary {k + 1} is kept in position and starts {off:.3g} deg out of the tangent plane there")
    return "".join("; " + x for x in out)


def held_row(S, se, crv):
    """S with its CV row at the edge se put on the curve crv, which that edge was before a neighbouring edge was aligned (the row's knots hold
    crv's: spans were only added, degrees only raised, so this is exact). Returns (S, how far the row had moved)."""
    from .curvefit import Basis
    du, dv, ku, kv, nu, nv, sp, sw = S
    along_v = se[0] == "U"
    d, k, n = (dv, kv, nv) if along_v else (du, ku, nu)
    row = lambda A: A[0 if se[1] == "0" else -1] if along_v else A[:, 0 if se[1] == "0" else -1]
    B = Basis(d, k)
    g = np.array([np.mean(k[i + 1:i + d + 1]) for i in range(n)])
    f = (g - k[d]) / (k[-d - 1] - k[d])
    a, b = crv[1][crv[0]], crv[1][-crv[0] - 1]
    C = Basis(crv[0], crv[1])(a + (b - a) * f)
    w = np.ones(len(crv[2])) if crv[3] is None else np.asarray(crv[3], dtype=float)
    H = np.linalg.solve(B(g), C @ np.c_[np.asarray(crv[2], dtype=float) * w[:, None], w])
    P = np.array(sp, dtype=float).reshape(nu, nv, 3)
    W = np.ones((nu, nv)) if sw is None else np.array(sw, dtype=float).reshape(nu, nv)
    new = H[:, :3] / H[:, 3:]
    far = float(np.linalg.norm(new - row(P), axis=1).max())
    row(P)[:] = new
    row(W)[:] = H[:, 3]
    return (du, dv, ku, kv, nu, nv, [tuple(map(float, q)) for q in P.reshape(-1, 3)],
            None if sw is None and np.abs(W - 1.0).max() < 1e-12 else [float(x) for x in W.ravel()]), far


def meet(sc, S0, want, sides, masters, medges, spec, nb, keys, names, held=()):
    """S0 with the continuity `want` ({boundary: level}) at its edges `sides` to `masters` at their edges `medges`, with new spans until it is
    reached (square_continuity). `held`: edges of S0 kept in position: where one does not start in a neighbouring boundary's tangent plane,
    that boundary misses its continuity at the corner, the new spans go there and a note says so (Alias' help: continuity then "usually
    fails" and the isoparms at the corner increase). nb: {boundary: (surface, edge)}; keys: {boundary: its option}. Returns (surface, notes)."""
    from .edges import edge_curve
    from .surfopts import angle_goal, edge_angles, tangent_angle
    from .trimedge import is_trim, joint
    notes = []
    rows = [(se, edge_curve(S0, se)) for se in held]

    def corners(S, k):
        """The parameter ranges at the ends of edge k that cannot be tangent (a boundary in position beside it) and have a span of 1/32 of the edge
        or less there: new spans would only make that shorter. [(from, to)], in parameters along the edge."""
        d, kn = (S[1], S[3]) if sides[k][0] == "U" else (S[0], S[2])
        a, b, inner = kn[d], kn[-d - 1], [x for x in kn if kn[d] < x < kn[-d - 1]]
        ends = {"0": (a, inner[0] if inner else b), "1": (inner[-1] if inner else a, b)}
        at = [ends[se[1]] for se in held if se[0] != sides[k][0]]
        return [(x, y) for x, y in at if (y - x) <= (b - a) / 32.0 * (1.0 + 1e-9)]

    def away(S, k, ts, dev):
        """dev without the values in `corners`."""
        ts, dev = np.asarray(ts, dtype=float), np.array(dev, dtype=float)
        for x, y in corners(S, k):
            dev[(ts >= x - 1e-12) & (ts <= y + 1e-12)] = 0.0
        return dev
    def corner_part(S, k):
        """How much of edge k near its corners is out of tangent, when that is the only part (else 0)."""
        if not held or want[k] == "ANGLE":
            return 0.0
        ts, ang = map(np.asarray, _edge_angles(sc, S, sides[k], masters[k], 257))
        f, off = (ts - ts[0]) / (ts[-1] - ts[0]), ang > SQUARE_G1_TOL
        part = max((min(x, 1.0 - x) for x in f[off]), default=0.0)
        return part + 1.0 / 256.0 if off.any() and part < 0.25 else 0.0
    goals = {k: angle_goal(sc, S0, sides[k], masters[k]) for k in want if want[k] == "ANGLE"}

    def off_angle(S, k, fs):                    # Tangent Angle: degrees from the angle wanted there
        a, b = goals[k]
        return np.abs((edge_angles(sc, S, sides[k], masters[k], fs) - (a + (b - a) * fs) + 180.0) % 360.0 - 180.0)
    max_new = int(spec.get("max_new_spans", 10))
    added = {k: 0 for k in want}
    extra = {"u": [], "v": []}
    while True:
        S = S0
        for d in ("u", "v"):
            for t in extra[d]:
                S = sc.surface_insert_knot(S, d, t)
        for k, level in want.items():
            try:
                if level == "ANGLE":
                    S = snap_knots(tangent_angle(sc, S, sides[k], masters[k], goals[k]))
                    continue
                if spec.get("explicit"):        # keep the spans as set: align to the master's edge as a curve on it
                    S = snap_knots(sc.align_surface_face(masters[k], "TRIM", S, sides[k], level, 1.0,
                                                         _edge_uv_line(masters[k], medges[k]), [0.0, 0.0, -1.0],
                                                         [], 0.0)[0])
                    continue
                if keys[k] in (spec.get("colinear_off") or ()) and level in ("G1", "G2") and spec.get(keys[k]) == level:
                    from .surfopts import skew_align    # Colinear off: the isoparms need not line up with the neighbour's
                    S = snap_knots(skew_align(sc, masters[k], medges[k], S, sides[k], level, max_new,
                                              spec.get("insert_mid", True) is not False)[0])
                    continue
                S = snap_knots(sc.align_surface(masters[k], medges[k], S, sides[k], level, 1.0)[0])
            except ValueError as e:
                notes.append(f"{names[k]}: {e}")
                return S, notes
        for se, c in rows:
            S = held_row(S, se, c)[0]
        bad = []
        for k, level in want.items():
            if level == "ANGLE":
                ang = float(np.max(off_angle(S, k, np.linspace(0.0, 1.0, 33))))
                if ang > SQUARE_G1_TOL:
                    bad.append((k, ang, 0.0))
                continue
            _gap, ang, crel = sc.face_edge_continuity(S, sides[k], masters[k], 40)
            if k in nb and is_trim(nb[k][1]):
                _gap, ang, crel = joint(*nb[k], S, sides[k], 40)      # (on the surface, not on the ribbon)
            if ang > SQUARE_G1_TOL or (level == "G2" and crel > SQUARE_G2_TOL):
                bad.append((k, ang, crel))
        todo = [k for k, _a, _c in bad if added[k] < max_new]
        if held:                                    # (a corner that cannot be reached gets no more spans)
            todo = [k for k in todo if want[k] == "ANGLE" or away(S, k, *_edge_angles(sc, S, sides[k], masters[k], 129)).max() > SQUARE_G1_TOL]
        if not todo:
            for k, ang, crel in bad:
                notes.append(f"{names[k]}: {want[k]} not reached "
                             + (f"within {free:.0%} of the edge from a boundary that is kept in position and does not start tangent there " if (free := corner_part(S, k)) else
                                f"in {max_new} new spans " if max_new else "with these spans ")
                             + f"({ang:.3g} deg" + (f", curvature {crel * 100:.2g}%" if want[k] == "G2" else "") + ")")
            return S, notes
        for k in todo:
            d = "v" if sides[k] in ("U0", "U1") else "u"
            deg = S[1] if d == "v" else S[0]
            kn = list(S[3] if d == "v" else S[2])
            brk = sorted(set(float(x) for x in kn[deg:len(kn) - deg]))
            if want[k] == "ANGLE":
                fs = np.linspace(0.0, 1.0, 33)
                ts, ang = brk[0] + (brk[-1] - brk[0]) * fs, off_angle(S, k, fs)
            else:
                ts, ang = _edge_angles(sc, S, sides[k], masters[k], 129 if held else 33)
                ang = away(S, k, ts, ang)
            t = float(ts[int(np.argmax(ang))])
            j = max(i for i in range(len(brk) - 1) if brk[i] <= t or i == 0)
            j = min(j, len(brk) - 2)
            mid = 0.5 * (brk[j] + brk[j + 1])
            h = 0.05 * (brk[j + 1] - brk[j])
            if spec.get("insert_mid", True) is False and brk[j] + h < t < brk[j + 1] - h:
                mid = t                         # Insert at Midpoint off: where the deviation is largest
            if not any(abs(mid - x) < 1e-12 for x in extra[d]):
                extra[d].append(mid)
            added[k] += 1


DRAFT_ANGLE_TOL = 0.1           # degrees: Alias' tangent tolerance, used by Multi-Surface Draft's fit


def draft_alias(sc, crv, pull, angle, length, side, ang_tol=DRAFT_ANGLE_TOL, max_spans=256, per_span=40,
                degree=None, spans=None, refine=True, v_degree=1, rot3d=False, vary=None, direction=None, away=None, radial=False):
    """Multi-Surface Draft as Alias 2027.1 (alias_check/DRAFT_2027.md): degree of the curve along, 1 across.
    The far edge is a least-squares fit (ends fixed) of the exact tilted edge on the curve's knots; every
    span whose rulings leave the exact draft direction by more than `ang_tol` degrees is bisected (in the
    curve's parameter) and the fit repeated. None for rational curves (the caller keeps the old build).
    Explicit Control (Alias 2027.1, measured): `degree` along and `spans` uniform spans in the curve's
    parameter instead of the curve's knots; refine False (Uniform Spans Explicit) keeps them, refine True
    (Maximum) halves every span while any span is off by more than `ang_tol`, at most `max_spans`; `v_degree`
    across (the straight rulings with evenly spaced CV rows).
    Angle Calculation (Alias 2027.1, measured on a curve rising along the pull): 2D Rotation (rot3d False, the
    build before v0.304.0) tilts the pull by the angle in the plane normal to the curve's projected tangent; 3D
    Rotation (Alias' default) makes the surface's draft the angle: the tangent plane through the tangent whose normal
    is at the angle to the plane normal to the pull, the ruling its steepest direction (also at the angle to the
    pull). Both are the same for a curve in a plane normal to the pull.
    Variable (not compared with Alias): vary = {"angle", "length"}: the values at the curve's end, linear in its arc length from
    `angle` / `length` at its start ("projected", a function of the angle that gives the tilt: the lengths are along the direction);
    or "angle_at" / "length_at": the value as a function of the fraction of the arc length (the manipulators, draftman.py).
    radial (Alias 2027.1, measured): the tangent planes of 3D Rotation, the rulings in them square to the curve.
    direction(point, tangent, angle in radians): other rulings than the pull's (Type Normal).
    away = (surface, distance, way): Length Mode Projected from a surface (Alias 2027.1, exact): every ruling so long that its end is the
    distance off the surface, carried on past its edges; way -1: as long as the ruling on the other side of the curve."""
    from .curveedit import basis_matrix
    pc, kn, cps, w = crv
    if w is not None and any(abs(x - 1.0) > 1e-12 for x in w):
        return None
    kn = [float(x) for x in kn]
    a, b = kn[pc], kn[-pc - 1]
    p = int(degree) if degree else pc
    uniform = spans is not None
    d = np.array(pull, dtype=np.float64)
    d /= np.linalg.norm(d)
    perp = np.cross(d, [1.0, 0.0, 0.0])
    if np.linalg.norm(perp) < 1e-6:
        perp = np.cross(d, [0.0, 1.0, 0.0])
    perp /= np.linalg.norm(perp)
    vary = vary or {}
    if vary:
        tt = np.linspace(a, b, 801)
        sl = np.cumsum(np.r_[0.0, np.linalg.norm(np.diff([sc.curve_eval(crv, float(t), 0)[0] for t in tt], axis=0), axis=1)])

    def value(t, v0, key):
        f = np.interp(t, tt, sl) / sl[-1]
        if key + "_at" in vary:
            return vary[key + "_at"](f)
        return v0 + (vary.get(key, v0) - v0) * f

    def lengths(ts):
        if away and not vary:
            return away.at(np.asarray(ts, dtype=np.float64))[:, None]
        if not vary:
            return length
        out = np.array(value(np.asarray(ts), length, "length"), dtype=np.float64)
        if vary.get("projected"):
            out = out / np.maximum(np.cos(np.radians(vary["projected"](value(np.asarray(ts), angle, "angle")))), 1e-6)
        return out[:, None]

    def ruling(t):
        r = sc.curve_eval(crv, float(t), 1)
        tg = np.array(r[1])
        nt = float(np.linalg.norm(tg))
        ang = math.radians(value(t, angle, "angle") if vary else angle)
        ca, sa = math.cos(ang), math.sin(ang)
        if direction is not None:
            return np.array(r[0]), direction(np.array(r[0]), tg, ang)
        if (rot3d or radial) and nt > 1e-12:    # 3D Rotation: the surface's draft is the angle
            T = tg / nt
            m = d - float(d @ T) * T
            ce = float(np.linalg.norm(m))
            bn = np.cross(T, d)
            sb = sa * side / ce if ce > 1e-9 else 2.0
            if abs(sb) <= 1.0 and np.linalg.norm(bn) > 1e-12:
                nrm = math.sqrt(1.0 - sb * sb) * bn / np.linalg.norm(bn) + sb * m / ce
                if radial:
                    q = np.cross(nrm, T)
                    return np.array(r[0]), q if float(q @ d) >= 0.0 else -q
                q = d - float(d @ nrm) * nrm
                return np.array(r[0]), q / np.linalg.norm(q)
        o = np.cross(d, tg)
        o = o / np.linalg.norm(o) if np.linalg.norm(o) > 1e-12 else perp
        return np.array(r[0]), d * ca + o * sa * side

    if away and not vary:
        import types
        X, off, way = away
        for e in ("U0", "U1", "V0", "V1"):
            try:
                X = sc.surface_extend(X, e, 4.0 * abs(length), True)
            except ValueError:
                pass

        def reach_at(t):
            """The length at which the ruling's end is `off` from the surface."""
            q, r = ruling(t)
            r, x0, x1 = r * way, 0.0, abs(length)
            f0, f1 = -off, sc.surface_closest(X, tuple(map(float, q + x1 * r)))[2] - off
            for _ in range(30):
                if abs(f1 - f0) < 1e-300:
                    break
                x0, x1, f0 = x1, min(max(x1 - f1 * (x1 - x0) / (f1 - f0), 0.2 * abs(length)), 5.0 * abs(length)), f1
                f1 = sc.surface_closest(X, tuple(map(float, q + x1 * r)))[2] - off
                if abs(f1) < 1e-10 * max(off, 1e-300):
                    break
            return x1
        kns = sorted(set(kn[pc:len(kn) - pc]))
        laws = [np.polynomial.chebyshev.Chebyshev.interpolate(lambda ts: np.array([reach_at(t) for t in ts]), 16, domain=[t0, t1])
                for t0, t1 in zip(kns, kns[1:])]
        away = types.SimpleNamespace(at=lambda ts: np.array([laws[min(max(int(np.searchsorted(kns, t, side="right")) - 1, 0), len(laws) - 1)](t)
                                                             for t in ts]))

    if uniform:                                           # Explicit Control: uniform spans in the curve's parameter
        inner = [a + (b - a) * i / max(1, int(spans)) for i in range(1, max(1, int(spans)))]
    else:
        inner = kn[pc + 1:-pc - 1]                        # the curve's own interior knots (multiplicities kept)
    extra = []
    while True:
        brk = sorted(set([a, b] + inner + extra))
        K = [a] * (p + 1) + sorted(inner + extra) + [b] * (p + 1)
        n = len(K) - p - 1
        # the fit: dense samples evenly in the curve's parameter (Alias' result is the continuous least squares)
        ns = int(min(4000, max(400, 8 * (b - a) / min(brk[j + 1] - brk[j] for j in range(len(brk) - 1)))))
        ts = list(np.linspace(a, b, ns + 1))
        base, dirs = zip(*(ruling(t) for t in ts))
        base, dirs = np.array(base), np.array(dirs)
        A = basis_matrix(K, p, ts)
        rows = []
        for T in (base, base + lengths(ts) * dirs):
            Q = np.zeros((n, 3))
            Q[0], Q[-1] = T[0], T[-1]
            if n > 2:
                rhs = T - np.outer(A[:, 0], Q[0]) - np.outer(A[:, -1], Q[-1])
                Q[1:-1] = np.linalg.lstsq(A[:, 1:-1], rhs, rcond=None)[0]
            rows.append(Q)
        # the check: the ruling direction per span against the exact draft direction
        cs, span_of = [], []
        for j in range(len(brk) - 1):
            for t in np.linspace(brk[j], brk[j + 1], per_span + 1):
                cs.append(float(t))
                span_of.append(j)
        span_of = np.array(span_of)
        dirs = np.array([ruling(t)[1] for t in cs])
        Ac = basis_matrix(K, p, cs)
        R = Ac @ rows[1] - Ac @ rows[0]
        cosang = np.einsum("ij,ij->i", R, dirs) / np.maximum(np.linalg.norm(R, axis=1), 1e-300)
        err = np.degrees(np.arccos(np.clip(cosang, -1.0, 1.0)))
        if vary:                                # (a variable length as close as the direction)
            want = np.abs(lengths(cs)[:, 0])
            err = np.where(want > 1e-6 * want.max(), err, 0.0)
            err = np.hypot(err, np.degrees(np.abs(np.linalg.norm(R, axis=1) - want) / max(float(want.max()), 1e-300)))
        bad = [j for j in range(len(brk) - 1) if err[span_of == j].max() > ang_tol]
        if uniform and bad:                     # Alias' Uniform Spans Maximum: every span halved
            bad = list(range(len(brk) - 1))
        if not refine or not bad or abs(length) < 1e-12 or len(brk) - 1 + len(bad) > max_spans:
            vd = max(1, int(v_degree))
            pts = [tuple(map(float, rows[0][c] + (rows[1][c] - rows[0][c]) * (k / vd)))
                   for c in range(n) for k in range(vd + 1)]
            return (p, vd, K, [0.0] * (vd + 1) + [1.0] * (vd + 1), n, vd + 1, pts, None)
        extra += [0.5 * (brk[j] + brk[j + 1]) for j in bad]


def _draft_input(sc, crv, spec, tilt):
    """Multi-Surface Draft's Modify Range and Variable: (the part of the curve, draft_alias' vary or None). tilt: the angle from the
    draft direction for the history's angle. Variable: the manipulators ("points", draftman.py; the older end_angle / end_length are
    two points at the ends, the same straight change)."""
    if spec.get("range"):
        from .draftcorner import curve_range
        crv = curve_range(sc, crv, *spec["range"])
    from .draftman import draft_points, value_law
    pts = draft_points(spec)
    if len(pts) < 2:
        return crv, None
    from .curves import polynomial
    crv = polynomial(crv, 3e-5)
    vary = {"angle_at": value_law([(p[0], p[1]) for p in pts])}
    if "bound" not in spec:                     # (To Surface: the length comes from the surface)
        vary["length_at"] = value_law([(p[0], p[2]) for p in pts])
    if spec.get("projected"):
        vary["projected"] = tilt
    return crv, vary


def along_dir(sc, S, crv):
    """"u" or "v": the surface direction that runs along the curve (compared at the curve's middle)."""
    a, b = crv[1][crv[0]], crv[1][-crv[0] - 1]
    r = sc.curve_eval(crv, 0.5 * (a + b), 1)
    p, t = np.array(r[0]), np.array(r[1])
    u, v, _d = sc.surface_closest(S, tuple(map(float, p)))
    (u0, u1), (v0, v1) = (S[2][0], S[2][-1]), (S[3][0], S[3][-1])
    hu, hv = 1e-4 * (u1 - u0), 1e-4 * (v1 - v0)
    uu = [min(max(u - hu, u0), u1), min(max(u + hu, u0), u1)]
    vv = [min(max(v - hv, v0), v1), min(max(v + hv, v0), v1)]
    P = np.array(sc.surface_eval(S, [(uu[0], v), (uu[1], v), (u, vv[0]), (u, vv[1])])[0])
    su, sv = P[1] - P[0], P[3] - P[2]
    tn = t / (np.linalg.norm(t) or 1.0)
    cu = abs(float(np.dot(su, tn))) / (np.linalg.norm(su) or 1.0)
    cv = abs(float(np.dot(sv, tn))) / (np.linalg.norm(sv) or 1.0)
    return "u" if cu >= cv else "v"


def explicit_rebuild(sc, S, along, d_along, d_across, s_along, s_across):
    """The surface refitted with the given degrees and spans; `along` ("u"/"v") is the first pair's direction."""
    if along == "u":
        return sc.surface_rebuild(S, d_along, d_across, s_along, s_across)
    return sc.surface_rebuild(S, d_across, d_along, s_across, s_along)


def _deviation(sc, A, B, n=24):
    """Largest distance between two surfaces at the same normalized parameters."""
    (u0, u1), (v0, v1) = (A[2][0], A[2][-1]), (A[3][0], A[3][-1])
    (p0, p1), (q0, q1) = (B[2][0], B[2][-1]), (B[3][0], B[3][-1])
    ts = np.linspace(0.0, 1.0, n)
    PA = np.array(sc.surface_eval(A, [(u0 + (u1 - u0) * a, v0 + (v1 - v0) * b) for a in ts for b in ts])[0])
    PB = np.array(sc.surface_eval(B, [(p0 + (p1 - p0) * a, q0 + (q1 - q0) * b) for a in ts for b in ts])[0])
    return float(np.max(np.linalg.norm(PA - PB, axis=1)))


def fewest_spans(sc, S, along, d_along, d_across, max_spans, tol):
    """Explicit Control with a maximum: the given degrees, one span across, the fewest spans along (up to
    max_spans) within tol of the surface; (surface, note)."""
    best, dev, k = None, None, 1
    while k <= max_spans:
        best = explicit_rebuild(sc, S, along, d_along, d_across, k, 1)
        dev = _deviation(sc, S, best)
        if dev <= tol:
            return best, ""
        if k == max_spans:
            break
        k = k + 1 if k < 8 else min(max_spans, 2 * k)
    return best, f"{max_spans} spans: deviation {dev:.3g}"


def surface_world(name):
    from . import surface_tuple
    o = object_named(name)
    if o is None:
        raise ValueError(f"input surface {name} is missing")
    return surface_tuple(o, world=True)


CV_OFFSET_STEPS = 100      # surface_cv_offset's steps at most (converges in a few on Alias' test surfaces)


def surface_cv_offset(S, dist):
    """Surface Offset, Offset Mode CV Offset, as Alias 2027.1 (alias_check/OFFSET_2027.md: a 2 x 2-span surface's
    25 CVs within 1e-5 mm, a bicubic patch within 0.028): the original's degrees and knots; every CV first moved by
    dist along the normal at its Greville point, then steps by (q - p) / sqrt(N_i(g_i) N_j(g_j)): p the surface's
    point at the CV's Greville parameters, q the closest point to p on the exact offset (for a boundary CV: on the
    exact offset of that edge), N_i, N_j its basis functions. With different corner distances (Variable Surface
    Offset) the step is repeated until the largest one is below 1e-4 of the distance (as Alias' curve CV Offset,
    alias_check/OFFSET_2027.md: Alias 2027.1's results are converged, each result point at a Greville parameter on
    the exact offset), an inner CV moving only along its Greville normal (the step's part along it). A constant
    distance takes the single step (Alias' result within 1e-5 mm; converged 1.27 mm off).
    dist may be four corner distances (u0 v0, u1 v0, u0 v1, u1 v1): the exact offset then has the bilinear
    distance between them (Alias 2027.1's Variable Surface Offset, alias_check/OFFSET_2027.md: the original's
    knots kept, the inner CVs moved along their Greville normals; CVs within 0.0023 mm of Alias' on a bicubic plate
    (all corners equal: 1e-5) and 0.0092 mm on a 2 x 1-span surface; one step only was 0.010 / 0.163)."""
    from . import sc
    from .curveedit import basis_matrix
    du, dv, ku, kv, nu, nv, P, W = S
    ku, kv = [float(x) for x in ku], [float(x) for x in kv]
    a, b, c, e = ku[du], ku[-du - 1], kv[dv], kv[-dv - 1]
    gu = [sum(ku[i + 1:i + du + 1]) / du for i in range(nu)]
    gv = [sum(kv[j + 1:j + dv + 1]) / dv for j in range(nv)]

    cn = tuple(float(x) for x in dist) if isinstance(dist, (tuple, list)) else (float(dist),) * 4

    def offp(uv):
        pts, nrm = sc.surface_eval(S, [(float(u), float(v)) for u, v in uv])
        pts, nrm = np.asarray(pts, dtype=np.float64), np.asarray(nrm, dtype=np.float64)
        w = np.asarray(uv, dtype=np.float64).reshape(-1, 2)
        s_, t_ = (w[:, 0] - a) / ((b - a) or 1.0), (w[:, 1] - c) / ((e - c) or 1.0)
        d = cn[0] * (1 - s_) * (1 - t_) + cn[1] * s_ * (1 - t_) + cn[2] * (1 - s_) * t_ + cn[3] * s_ * t_
        return pts + d[:, None] * nrm / np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-300)

    G = np.asarray(P, dtype=np.float64).reshape(nu, nv, 3)
    grev = [(u, v) for u in gu for v in gv]
    Q0 = G + (offp(grev).reshape(nu, nv, 3) - np.asarray(sc.surface_eval(S, grev)[0]).reshape(nu, nv, 3))
    start = (du, dv, ku, kv, nu, nv, [tuple(map(float, q)) for q in Q0.reshape(-1, 3)], W)
    F0 = np.asarray(sc.surface_eval(start, grev)[0], dtype=np.float64).reshape(nu, nv, 3)
    Nu = np.diag(basis_matrix(ku, du, np.array(gu)))
    Nv = np.diag(basis_matrix(kv, dv, np.array(gv)))
    hu, hv = 1e-6 * ((b - a) or 1.0), 1e-6 * ((e - c) or 1.0)

    def closest(p, u, v, free_u, free_v):              # Gauss-Newton on the exact offset (finite differences)
        for _ in range(50):
            u2 = u + hu if u + hu <= b else u - hu
            v2 = v + hv if v + hv <= e else v - hv
            O = offp([(u, v), (u2, v), (u, v2)])
            cols = []
            if free_u:
                cols.append((O[1] - O[0]) / (u2 - u))
            if free_v:
                cols.append((O[2] - O[0]) / (v2 - v))
            st = np.linalg.lstsq(np.stack(cols, axis=1), p - O[0], rcond=None)[0]
            k = 0
            if free_u:
                u, k = min(max(u + st[0], a), b), 1
            if free_v:
                v = min(max(v + st[k], c), e)
            if np.abs(st).max() < 1e-13 * max(b - a, e - c, 1.0):
                break
        return offp([(u, v)])[0]

    ng = np.asarray(sc.surface_eval(S, grev)[1], dtype=np.float64).reshape(nu, nv, 3)
    ng = ng / np.maximum(np.linalg.norm(ng, axis=2, keepdims=True), 1e-300)
    stop = 1e-4 * (max(abs(x) for x in cn) or 1.0)
    variable = max(cn) - min(cn) > 1e-12      # a constant offset takes Alias' single step (a 2 x 2-span surface
    Q, F = Q0.copy(), F0                       # within 1e-5 mm; run to convergence it is 1.27 mm off)
    for _step in range(CV_OFFSET_STEPS if variable else 1):
        emax = 0.0
        for i in range(nu):
            for j in range(nv):
                bi, bj = i in (0, nu - 1), j in (0, nv - 1)
                q = offp([(gu[i], gv[j])])[0] if (bi and bj) else closest(F[i, j], gu[i], gv[j], not bi, not bj)
                E = q - F[i, j]
                emax = max(emax, float(np.linalg.norm(E)))
                if variable and not (bi or bj):
                    E = float(E @ ng[i, j]) * ng[i, j]
                Q[i, j] = Q[i, j] + E / np.sqrt(max(Nu[i] * Nv[j], 1e-12))
        if emax < stop:
            break
        cur = (du, dv, ku, kv, nu, nv, [tuple(map(float, q)) for q in Q.reshape(-1, 3)], W)
        F = np.asarray(sc.surface_eval(cur, grev)[0], dtype=np.float64).reshape(nu, nv, 3)
    return (du, dv, ku, kv, nu, nv, [tuple(map(float, q)) for q in Q.reshape(-1, 3)], W)


WALL_EDGES = ("V1", "U0", "V0", "U1")       # Alias 2027.1 makes them in this order: wall, wall#2, wall#3, wall#4


def _edge_row(S, edge):
    """(degree, knots, CVs, weights) of a clamped surface's edge: its boundary row of CVs."""
    du, dv, ku, kv, nu, nv, P, W = S
    if edge in ("U0", "U1"):
        i = 0 if edge == "U0" else nu - 1
        idx = [i * nv + j for j in range(nv)]
        deg, k = dv, list(kv)
    else:
        j = 0 if edge == "V0" else nv - 1
        idx = [i * nv + j for i in range(nu)]
        deg, k = du, list(ku)
    return deg, [float(x) for x in k], [tuple(map(float, P[i])) for i in idx], None if W is None else [float(W[i]) for i in idx]


def offset_wall(sc, S, O, edge):
    """Surface Offset's Create Wall (Alias 2027.1): the ruled surface from the original's edge to the offset's edge:
    the edge's degree and knots along U (both edges made compatible), degree 1 across, V from the original to the
    offset, its range the mean distance of the CV pairs in centimetres (as Alias: 0.52262 for 5.2262 mm)."""
    import numpy as np
    from .units import mm_per_unit
    a = _edge_row(S, edge)
    b = _edge_row(O, edge)
    k0, k1 = a[1][a[0]], a[1][-a[0] - 1]

    def norm(c):
        lo, hi = c[1][c[0]], c[1][-c[0] - 1]
        return (c[0], [(x - lo) / (hi - lo) for x in c[1]], c[2], c[3])

    a, b = norm(a), norm(b)

    def inner(c):
        return sorted(round(x, 12) for x in c[1][c[0] + 1:-c[0] - 1])

    for t in inner(b):                          # the offset's extra knots into the original's edge and back
        if inner(a).count(t) < inner(b).count(t):
            a = sc.curve_insert_knot(a, t)
    for t in inner(a):
        if inner(b).count(t) < inner(a).count(t):
            b = sc.curve_insert_knot(b, t)
    if len(a[2]) != len(b[2]):
        raise ValueError("the edges could not be made compatible")
    PA, PB = np.array(a[2], dtype=np.float64), np.array(b[2], dtype=np.float64)
    L = float(np.mean(np.linalg.norm(PB - PA, axis=1))) * mm_per_unit() / 10.0
    ku = [k0 + (k1 - k0) * float(x) for x in a[1]]
    pts, w = [], None
    if a[3] is not None or b[3] is not None:
        wa = a[3] or [1.0] * len(PA)
        wb = b[3] or [1.0] * len(PB)
        w = []
    for i in range(len(PA)):
        pts += [tuple(map(float, PA[i])), tuple(map(float, PB[i]))]
        if w is not None:
            w += [float(wa[i]), float(wb[i])]
    return (a[0], 1, ku, [0.0, 0.0, L, L], len(PA), 2, pts, w)


def _edge_rows(S, edge):
    """(edge row, the row next to it, knots along the edge, degree along) of a surface's edge U0 / U1 / V0 / V1."""
    du, dv, ku, kv, nu, nv, P, _W = S
    P = np.asarray(P, dtype=np.float64).reshape(nu, nv, 3)
    if edge == "U0":
        return P[0], P[1], [float(x) for x in kv], dv
    if edge == "U1":
        return P[-1], P[-2], [float(x) for x in kv], dv
    if edge == "V0":
        return P[:, 0], P[:, 1], [float(x) for x in ku], du
    return P[:, -1], P[:, -2], [float(x) for x in ku], du


def _with_next_row(S, edge, row):
    du, dv, ku, kv, nu, nv, P, W = S
    P = np.asarray(P, dtype=np.float64).reshape(nu, nv, 3).copy()
    if edge == "U0":
        P[1] = row
    elif edge == "U1":
        P[-2] = row
    elif edge == "V0":
        P[:, 1] = row
    else:
        P[:, -2] = row
    return (du, dv, ku, kv, nu, nv, [tuple(map(float, q)) for q in P.reshape(-1, 3)], W)


def _unit_knots(k, d, rev=False):
    lo, hi = k[d], k[len(k) - d - 1]
    u = [(x - lo) / (hi - lo) for x in k]
    return [1.0 - x for x in reversed(u)] if rev else u


def shared_edges(SA, SB, tol, max_angle=2.0):
    """[(edge of A, edge of B, reversed)]: edges where the surfaces A and B meet with the same CVs and knots (B's
    edge reversed or not) and are tangent (the rows next to the edge within max_angle degrees) - the pairs Surface
    Offset's Keep Continuity joins."""
    out = []
    for ea in ("U0", "U1", "V0", "V1"):
        Ea, Ra, ka, da = _edge_rows(SA, ea)
        for eb in ("U0", "U1", "V0", "V1"):
            Eb, Rb, kb, db = _edge_rows(SB, eb)
            if len(Ea) != len(Eb) or da != db:
                continue
            for rev in (False, True):
                E2, L = (Eb[::-1], Rb[::-1]) if rev else (Eb, Rb)
                if float(np.abs(Ea - E2).max()) > tol:
                    continue
                if max(abs(x - y) for x, y in zip(_unit_knots(ka, da), _unit_knots(kb, db, rev))) > 1e-6:
                    continue
                a, b = Ra - Ea, E2 - L
                na, nb = np.linalg.norm(a, axis=1), np.linalg.norm(b, axis=1)
                ok = (na > 1e-12) & (nb > 1e-12)
                cos = np.einsum("ij,ij->i", a[ok], b[ok]) / (na[ok] * nb[ok])
                if ok.any() and float(np.degrees(np.arccos(np.clip(cos.min(), -1, 1)))) <= max_angle:
                    out.append((ea, eb, rev))
    return out


def keep_continuity(sc, S, edge, N, nedge, rev):
    """Surface Offset's Keep Continuity G1 (Alias 2027.1, alias_check/OFFSET_2027.md): the offset S of a surface
    tangent to its neighbour, whose offset is N, has the CVs next to the shared edge moved so that S and N are
    tangent there. The edge rows stay (the fitted offsets' edges may differ slightly, as Alias'); each CV moves along
    the normal at its Greville point; at those points the slopes of both sides (the normal component of the cross
    derivative over its length) are set to their mean, i.e. both sides turn by the same angle. The neighbour moves
    its own row the same way. Exact (1e-5 mm) at the corners of Alias' test, within 0.006 mm between them.
    Returns S unchanged if the two edges are not compatible (same CV count and knots)."""
    from .curveedit import basis_matrix
    E, R, k, d = _edge_rows(S, edge)
    E2, L, k2, d2 = _edge_rows(N, nedge)
    if len(E) != len(E2) or d != d2 or max(abs(x - y) for x, y in zip(_unit_knots(k, d), _unit_knots(k2, d2, rev))) > 1e-6:
        return S, False
    if rev:
        E2, L = E2[::-1], L[::-1]
    m = len(E)
    g = [sum(k[i + 1:i + d + 1]) / d for i in range(m)]
    Bm = basis_matrix(k, d, g)
    cE = (d, k, [tuple(map(float, q)) for q in E], None)
    cE2 = (d, k, [tuple(map(float, q)) for q in E2], None)

    def te(v):
        return (np.asarray(sc.curve_eval(cE, float(v), 1)[1], dtype=np.float64)
                + np.asarray(sc.curve_eval(cE2, float(v), 1)[1], dtype=np.float64))

    def unit(x):
        n = float(np.linalg.norm(x))
        return x / n if n > 1e-300 else x

    tes = [te(v) for v in g]
    ns = np.array([unit(np.cross((R[j] - E[j]) + (E2[j] - L[j]), tes[j])) for j in range(m)])
    A, rhs = [], []
    for i, v in enumerate(g):
        b = Bm[i]
        e, r, e2, l = b @ E, b @ R, b @ E2, b @ L
        n = unit(np.cross((r - e) + (e2 - l), tes[i]))
        dR, dL = r - e, e2 - l
        lR, lL = float(np.linalg.norm(dR)), float(np.linalg.norm(dL))
        if lR < 1e-300 or lL < 1e-300:
            return S, False
        tg = 0.5 * (float(n @ dL) / lL + float(n @ dR) / lR)
        A.append(b * (ns @ n))
        rhs.append(tg * lR - float(n @ dR))
    a = np.linalg.lstsq(np.array(A), np.array(rhs), rcond=None)[0]
    return _with_next_row(S, edge, R + a[:, None] * ns), True


def surface_offset_fit(S, dist, tol, per_span=6, max_spans=64, edge_accuracy=False, mode="AUTOMATIC", explicit=None, old=False,
                       rational=True):
    """Surface Offset as Alias 2027.1 (alias_check/OFFSET_2027.md; CVs within 5e-6 mm on its recorded surfaces): the
    exact offset sampled at 2 x degree equal steps of the original's parameter per span (Alias, degrees 2 to 5; a degree-1
    direction only at the span ends; old: `per_span` up to degree 5, as before 2026-12-26); the samples' parameters on the result follow the chord ratio (offset chord /
    original chord) along the middle isoparm of the other direction, scaled to the original's range, and the
    result's knots are those parameters at the span breaks; offsetrule.end_weighted_fit in u and in v. While the
    deviation at the sample points (the result's distance to the original against the offset distance) is above tol,
    each direction gets a break where _refine_offset puts it. Alias' option Edge Accuracy (off by default) also checks
    the samples on the surface's boundary; off, only the inner samples count (so a ruled surface, sampled only on its
    edges across, keeps its 1 x 1 offset as Alias does).
    mode "CV": surface_cv_offset. mode "ORIGINAL" (Alias' Offset Mode Original): the original's degrees and knots, no
    splitting. mode "EXPLICIT" with explicit = (degree u, degree v, spans u, spans v): the breaks evenly spaced in the
    original's parameter, 2 x degree samples per span of the result, the same map and fit. A negative spans value in
    explicit is Alias' Max UV: the Automatic refinement with the explicit degrees, at most that many spans in each direction (Alias 2027.1,
    alias_check/offset_maxuv_2027.json).
    A rational surface's offset is rational (Alias 2027.1; not with old or rational=False): the original's weights with the
    breaks inserted, the points fitted with them (a cylinder's offset is the exact cylinder, one span).
    Returns (SurfT, (spans u, spans v), deviation)."""
    from . import sc
    from .curveedit import basis_matrix
    from .offsetrule import MIN_SPAN_MM, end_weighted_fit, keep_clear, rational_surface_fit, weights_on
    from .surfedit import clamped_surface
    if mode != "CV":                            # a closed (periodic) surface: the fit needs clamped knots
        S = clamped_surface(S)
    du, dv, ku, kv, nu, nv, P, W = S
    ku, kv = [float(x) for x in ku], [float(x) for x in kv]
    u0, u1, v0, v1 = ku[du], ku[-du - 1], kv[dv], kv[-dv - 1]
    corners = tuple(dist) if isinstance(dist, (tuple, list)) else (dist, dist, dist, dist)

    def params(k, d, ns):
        ks = sorted(set(k[d:len(k) - d]))
        out = [ks[0]]
        for lo, hi in zip(ks, ks[1:]):
            out += list(np.linspace(lo, hi, ns + 1)[1:])
        return np.array(out), len(ks) - 1, ks

    def both(us, vs):
        uv = [(float(u), float(v)) for u in us for v in vs]
        pts, nrm = sc.surface_eval(S, uv)
        pts, nrm = np.asarray(pts, dtype=np.float64), np.asarray(nrm, dtype=np.float64)
        nrm = nrm / np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-300)
        # distance: bilinear between the four corners (u0v0, u1v0, u0v1, u1v1); constant for a plain offset
        s_ = np.repeat((np.asarray(us) - u0) / ((u1 - u0) or 1.0), len(vs))
        t_ = np.tile((np.asarray(vs) - v0) / ((v1 - v0) or 1.0), len(us))
        d = (corners[0] * (1 - s_) * (1 - t_) + corners[1] * s_ * (1 - t_) + corners[2] * (1 - s_) * t_
             + corners[3] * s_ * t_)
        shape = (len(us), len(vs), 3)
        return pts.reshape(shape), (pts + d[:, None] * nrm).reshape(shape)

    def chord_map(ts, base, offs, a, b):
        dc = np.linalg.norm(np.diff(base, axis=0), axis=1)
        do = np.linalg.norm(np.diff(offs, axis=0), axis=1)
        r = np.where(dc > 1e-300, do / np.maximum(dc, 1e-300), 1.0)
        acc = np.concatenate([[0.0], np.cumsum(np.diff(ts) * r)])
        return a + (b - a) * acc / (acc[-1] or 1.0)

    def steps(d, p):
        # Alias' 6 per span; from degree 6 on that is not more samples than CVs (the fit then passes through them all
        # and the deviation there is always 0: a degree 7 offset stayed 1 span, 0.19 mm off at tolerance 0.1): 2 x degree
        # as the curve offset (offsetrule.sample_count)
        return 1 if d == 1 else per_span if old and p < per_span else 2 * p

    def fit(fu, fv, pu=du, pv=dv, nsu=None, nsv=None):
        us, su, bu = params(fu, pu, nsu or steps(du, pu))
        vs, sv, bv = params(fv, pv, nsv or steps(dv, pv))
        Pu, Ou = both(us, [0.5 * (v0 + v1)])
        Pv, Ov = both([0.5 * (u0 + u1)], vs)
        mu = chord_map(us, Pu[:, 0], Ou[:, 0], u0, u1)
        mv = chord_map(vs, Pv[0], Ov[0], v0, v1)
        to_u = dict(zip(bu, [float(mu[int(np.argmin(np.abs(us - b)))]) for b in bu]))
        to_v = dict(zip(bv, [float(mv[int(np.argmin(np.abs(vs - b)))]) for b in bv]))
        ru = [to_u.get(x, x) for x in fu]
        rv = [to_v.get(x, x) for x in fv]
        base, G = both(us, vs)
        size = float(np.linalg.norm(np.ptp(base.reshape(-1, 3), axis=0)))
        for q in (np.s_[0, :], np.s_[-1, :], np.s_[:, 0], np.s_[:, -1]):
            if np.ptp(base[q], axis=0).max() <= 1e-9 * size and np.ptp(G[q], axis=0).max() <= 1e-5 * size:
                G[q] = G[q].mean(axis=0)        # a smooth pole (sphere) stays one point: its normal is a limit, with noise
        Bu, Bv = basis_matrix(ru, pu, mu), basis_matrix(rv, pv, mv)
        nu_, nv_ = Bu.shape[1], Bv.shape[1]
        Wn = None
        if W is not None and rational and not old and (pu, pv) == (du, dv):
            Wn = weights_on(du, ku, np.asarray(W, dtype=np.float64).reshape(nu, nv), fu)
            Wn = None if Wn is None else weights_on(dv, kv, Wn.T, fv)
        if Wn is not None:
            Wn = Wn.T
            Q = rational_surface_fit(Bu, Bv, Wn, G)
            Fw = Bu @ Wn @ Bv.T
        else:
            Q = np.einsum("ai,ijk,bj->abk", end_weighted_fit(Bu, np.eye(len(us))), G, end_weighted_fit(Bv, np.eye(len(vs))))
        # the deviation at the sample points (as Alias): how far the result's distance to the original is from the
        # offset distance there (along the surface the result may run off the samples' parameters)
        F = np.einsum("ia,abk,jb->ijk", Bu, Q if Wn is None else Q * Wn[:, :, None], Bv)
        if Wn is not None:
            F = F / Fw[:, :, None]
        E = np.zeros(F.shape[:2])
        # a rational surface (cylinder, cone ...) is checked on its edges too: a result without weights of a
        # 2 x 1 cylinder sampled only on its edges kept 1 x 1 spans, millimetres off
        # Alias 2027.1 checks the edge samples too with Edge Accuracy off (a 2 x 3 degree surface: its 7 x 3 spans come
        # out so), but not where a direction has no samples inside (a ruled skin stays 1 x 1, 0.14 mm off at 0.1)
        inside = min(F.shape[0], F.shape[1]) > 2
        lo = 0 if edge_accuracy or W is not None or (inside and not old) else 1
        at = np.s_[lo:F.shape[0] - lo, lo:F.shape[1] - lo]
        want = np.sqrt((((G - base)[at]) ** 2).sum(axis=2))
        E[at] = np.abs(dense.closest(S, F[at].reshape(-1, 3))[:, 2].reshape(want.shape) - want)
        # equal deviations (a symmetric surface): the last one, as Alias on mx_a
        i, j = (int(x) for x in np.argwhere(E >= E.max() * (1.0 - 1e-6))[-1])
        res = (pu, pv, ru, rv, Q.shape[0], Q.shape[1], [tuple(map(float, q)) for q in Q.reshape(-1, 3)],
               None if Wn is None else [float(x) for x in Wn.reshape(-1)])

        def worst():
            """The original's parameters of the largest deviation: the peak next to the worst sample."""
            s, t = float(us[i]), float(vs[j])
            if 0 < i < len(us) - 1 and 0 < j < len(vs) - 1:
                pk = offset_peak(res, S, (float(mu[i]), float(mv[j])), (s, t))
                if pk is not None and us[i - 1] < pk[0] < us[i + 1] and vs[j - 1] < pk[1] < vs[j + 1]:
                    return pk
            return s, t
        return res, (su, sv), float(E.max()), worst

    def clear(axis, ks, x):
        """x kept Alias' default Min. Span Length (0.1 mm) from the breaks ks; None when there is no room."""
        from .units import mm_per_unit
        m = [(float(q), 0.5 * (v0 + v1)) if axis == 0 else (0.5 * (u0 + u1), float(q)) for q in np.linspace(ks[0], ks[-1], 65)]
        L = float(np.linalg.norm(np.diff(np.asarray(sc.surface_eval(S, m)[0], dtype=np.float64), axis=0), axis=1).sum())
        return keep_clear(ks, x, MIN_SPAN_MM / mm_per_unit() * (ks[-1] - ks[0]) / max(L, 1e-300))

    def refine(fu, fv, fitf, pu, pv, cap):
        return _refine_offset(fu, fv, fitf, pu, pv, cap, tol, clear)

    spans0 = (len(set(ku[du:len(ku) - du])) - 1, len(set(kv[dv:len(kv) - dv])) - 1)
    if mode == "CV" and not isinstance(dist, (tuple, list)):
        return surface_cv_offset(S, dist), spans0, 0.0
    if mode == "AUTOMATIC" and max(corners) - min(corners) > 1e-12:
        # Variable Surface Offset with different corners: Alias 2027.1 keeps the original's knots and offsets the
        # CVs as its CV Offset does (2026-12-14, two surfaces; the plain fit here was 0.094 / 0.456 mm off)
        return surface_cv_offset(S, corners), spans0, 0.0
    if mode == "EXPLICIT" and explicit:
        # a negative degree is Alias' Min UV: the original's degree, raised to it when lower (Alias 2027.1)
        eu, ev = (max(-int(x), d) if int(x) < 0 else int(x) for x, d in zip(explicit[:2], (du, dv)))
        if int(explicit[2]) < 0:                # Max UV: Automatic with these degrees, capped
            pu, pv, cap = max(1, eu), max(1, ev), max(1, -int(explicit[2]))
            bku0 = sorted(set(ku[du:len(ku) - du]))
            bkv0 = sorted(set(kv[dv:len(kv) - dv]))
            nsu, nsv = (per_span if old and pu == du else 2 * pu), (per_span if old and pv == dv else 2 * pv)
            fitp = (lambda a, b: fit(a, b, pu, pv, nsu, nsv))

            def thin(b, c):
                # more spans than allowed: Alias 2027.1 (2026-12-14) keeps breaks spread over the original's (4 spans,
                # Spans 3: breaks 0.9965 and 3.0035 of 0 .. 4); here every (n / c)-th break, then the fit
                n = len(b) - 1
                return b if n <= c else [b[int(round(i * n / c))] for i in range(c + 1)]

            def capped(cu, cv):
                bu, bv = thin(bku0, cu), thin(bkv0, cv)
                return refine([u0] * pu + bu + [u1] * pu, [v0] * pv + bv + [v1] * pv, fitp, pu, pv, (cu, cv))
            # Alias 2027.1 (2026-12-14): Max UV is the Automatic result capped in each direction; a direction is not
            # refined past Automatic's count (a 4 x 2-span surface, Spans 3: 3 x 2, Automatic 4 x 2)
            _r, (au, av), _e = capped(max(cap, len(bku0) - 1, 64), max(cap, len(bkv0) - 1, 64))
            return capped(min(cap, au), min(cap, av))
        pu, pv, su, sv = (max(1, int(x)) for x in (eu, ev, explicit[2], explicit[3]))
        fu = [u0] * (pu + 1) + list(np.linspace(u0, u1, su + 1)[1:-1]) + [u1] * (pu + 1)
        fv = [v0] * (pv + 1) + list(np.linspace(v0, v1, sv + 1)[1:-1]) + [v1] * (pv + 1)
        return fit(fu, fv, pu, pv, 2 * pu, 2 * pv)[:3]
    if mode == "ORIGINAL":
        return fit(list(ku), list(kv))[:3]
    return refine(list(ku), list(kv), fit, du, dv, max_spans)


def offset_peak(R, S, uv, st, steps=40):
    """The parameters (s, t) on S where the distance between R and S has its local extremum next to R(uv) / S(st): the
    line between them square to both (Newton in the four parameters). None when it does not settle."""
    from . import sc
    x = np.array([*uv, *st], dtype=np.float64)
    lohi = []
    for T in (R, S):
        lohi += [(float(T[2][T[0]]), float(T[2][-T[0] - 1])), (float(T[3][T[1]]), float(T[3][-T[1] - 1]))]
    lo, hi = np.array(lohi).T
    h = 1e-4 * (hi - lo)
    grid = [(i, j) for i in (-1, 0, 1) for j in (-1, 0, 1)]

    def local(T, a, b, ha, hb):
        X = dict(zip(grid, np.asarray(sc.surface_eval(T, [(a + i * ha, b + j * hb) for i, j in grid])[0], dtype=np.float64)))
        return (X[0, 0], (X[1, 0] - X[-1, 0]) / (2 * ha), (X[0, 1] - X[0, -1]) / (2 * hb),
                (X[1, 0] - 2 * X[0, 0] + X[-1, 0]) / ha ** 2, (X[1, 1] - X[1, -1] - X[-1, 1] + X[-1, -1]) / (4 * ha * hb),
                (X[0, 1] - 2 * X[0, 0] + X[0, -1]) / hb ** 2)

    for _ in range(steps):
        if np.any(x < lo + h) or np.any(x > hi - h):
            return None
        p, a, b, aa, ab, bb = local(R, x[0], x[1], h[0], h[1])
        q, c, d, cc, cd, dd = local(S, x[2], x[3], h[2], h[3])
        r = p - q
        J = np.array([[a @ a + r @ aa, a @ b + r @ ab, -(c @ a), -(d @ a)],
                      [a @ b + r @ ab, b @ b + r @ bb, -(c @ b), -(d @ b)],
                      [a @ c, b @ c, r @ cc - c @ c, r @ cd - c @ d],
                      [a @ d, b @ d, r @ cd - c @ d, r @ dd - d @ d]])
        try:
            y = np.linalg.solve(J, -np.array([r @ a, r @ b, r @ c, r @ d]))
        except np.linalg.LinAlgError:
            return None
        x = x + y
        if float(np.max(np.abs(y) / (hi - lo))) < 1e-9:
            return float(x[2]), float(x[3])
    return None


def _refine_offset(fu, fv, fit, du, dv, max_spans, tol, clear):
    """Surface Offset's refinement (Alias 2027.1, alias_check/OFFSET_2027.md): while the deviation is above tol one
    break is added in u and one in v (each direction at most max_spans), where each puts a Greville point on the place
    of the largest deviation (offsetrule.greville_break, the rule of the curve offset). Where
    the surface bends tighter than the offset distance the offset folds and no number of spans helps: it stops when as
    many steps as there were spans (and 4 more) brought less than 10 % (before: up to 64 x 64 spans, minutes of
    computing), with the best fit so far. Alias goes on there (12 x 12 to 17 x 16 spans, folded, 0.31 to 2.7 mm off where
    Surfcore's 1 x 1 to 3 x 3 are 0.22 to 1.0 off): a wanted difference."""
    from .offsetrule import greville_break
    mu, mv = max_spans if isinstance(max_spans, tuple) else (max_spans, max_spans)   # a cap per direction
    best = low = fit(fu, fv)
    mark, left = best[2], max(best[1]) + 4
    while best[2] > tol and (best[1][0] < mu or best[1][1] < mv) and left > 0:
        at = best[3]()
        grown = False
        for axis, (k_, d_, n_, m_) in enumerate(((fu, du, best[1][0], mu), (fv, dv, best[1][1], mv))):
            ks = sorted(set(k_[d_:len(k_) - d_]))
            if n_ < m_ and ks[0] < at[axis] < ks[-1]:
                x = clear(axis, ks, greville_break(ks, at[axis], d_))
                b = min(ks, key=lambda q: abs(q - (at[axis] if x is None else x)))
                i = min(max(int(np.searchsorted(ks, at[axis], side="right")) - 1, 0), len(ks) - 2)
                if k_.count(b) > 1 and ks[0] < b < ks[-1] and (x is None or abs(x - b) < 0.05 * (ks[i + 1] - ks[i])):
                    x = 0.5 * (ks[i] + ks[i + 1])       # at a repeated knot (the arcs of a cylinder) a break beside it
                    # leaves a sliver that folds: the middle of the span
                if x is not None:
                    k_.append(x)
                    k_.sort()
                    grown = True
        if not grown:
            break
        best = fit(fu, fv)
        low = best if best[2] < low[2] else low
        left -= 1
        if best[2] < 0.9 * mark:
            mark, left = best[2], max(best[1]) + 4
    return (best if best[2] <= tol else low)[:3]


CROWN_MODES = [("OFF", "Off", "Ruled: degree 1 across (Alias' default)"),
               ("PROPORTIONAL", "Proportional", "Crown height as a fraction of the width (Alias' slider 0 .. 0.1)"),
               ("ABSOLUTE", "Absolute", "Crown height as a length")]


def crown_spec(op):
    """The crown of Skin / Multi-Surface Draft from the operator's options (None when off)."""
    if op.crown_mode == "OFF":
        return None
    cr = {"mode": op.crown_mode, "value": op.crown_proportional if op.crown_mode == "PROPORTIONAL"
          else op.crown_absolute, "flip": bool(op.crown_flip)}
    shape, pos = getattr(op, "crown_shape", 1.0), getattr(op, "crown_position", 0.0)   # tools without them: 1, 0
    if getattr(op, "crown_type", "CENTRAL") == "END":
        cr["type"], cr["rule"] = "END", "ALIAS2027"         # (without the key: the far CV set off the ruling, before 2026-12-26)
    if abs(shape - 1.0) > 1e-9:
        cr["shape"] = round(float(shape), 6)
    if abs(pos) > 1e-9:
        cr["position"] = round(float(pos), 6)
    return cr


def draw_crown(op, layout):
    layout.prop(op, "crown_mode")
    if op.crown_mode != "OFF":
        layout.prop(op, "crown_proportional" if op.crown_mode == "PROPORTIONAL" else "crown_absolute")
        layout.prop(op, "crown_flip")
        if hasattr(op, "crown_shape"):
            layout.prop(op, "crown_shape")
            layout.prop(op, "crown_position")
        if hasattr(op, "crown_type"):
            layout.prop(op, "crown_type", expand=True)


def _ray_surface(sc, T, a, d, s):
    """The point a + s d on surface T (Newton along the ray from the guess s, through T's closest points)."""
    for _ in range(60):
        q = a + d * s
        u, v, _dd = sc.surface_closest(T, tuple(map(float, q)))
        c, n = (np.array(x[0]) for x in sc.surface_eval(T, [(u, v)]))
        den = float(d @ n)
        if abs(den) < 1e-9:
            raise ValueError("the draft runs along the bounding surface")
        step = float((c - q) @ n) / den
        s += step
        if abs(step) <= 1e-12 * (1.0 + abs(s)):
            break
    return s


def draft_to_bound(sc, S, T):
    """Multi-Surface Draft To Surface (Alias 2027 help: the length comes from a bounding surface): the far edge of
    the (long) ruled draft S moved onto surface T: at stations along the curve each ruling is cut where it meets T,
    and the far CV row is fitted through those points (the curve's knots kept)."""
    from .curveedit import basis_matrix
    du, dv, ku, kv, nu, nv, pts, w = S
    P = np.asarray(pts, dtype=np.float64).reshape(nu, nv, 3)
    tr = False
    if not (dv == 1 and nv == 2):
        if du == 1 and nu == 2:
            tr = True
            P = P.transpose(1, 0, 2)
            du, dv, ku, kv = dv, du, kv, ku
        else:
            raise ValueError("To Surface needs a ruled draft")
    n_ = P.shape[0]
    ts = np.linspace(ku[du], ku[-du - 1], max(8 * n_, 41))
    k_tr = (lambda t, v: (v, t)) if tr else (lambda t, v: (t, v))
    E, guess = [], None
    for t in ts:
        a, b = (np.array(x) for x in sc.surface_eval(S, [k_tr(t, kv[0]), k_tr(t, kv[-1])])[0])
        L = float(np.linalg.norm(b - a))
        d = (b - a) / L
        if guess is None:
            guess = float(np.linalg.norm(np.array(sc.surface_eval(T, [sc.surface_closest(T, tuple(map(float, a)))[:2]])[0][0]) - a))
        guess = _ray_surface(sc, T, a, d, guess)
        if guess <= 0.0:
            raise ValueError("the bounding surface is behind the curve")
        E.append(a + d * guess)
    N = basis_matrix(list(ku), du, ts)
    B = np.linalg.lstsq(N, np.array(E), rcond=None)[0]
    P = P.copy()
    P[:, 1] = B
    if tr:
        P = P.transpose(1, 0, 2)
        du, dv, ku, kv = dv, du, kv, ku
    return (du, dv, list(ku), list(kv), P.shape[0], P.shape[1], [tuple(map(float, q)) for q in P.reshape(-1, 3)], w)


def _check_size(f, surfs):
    """A fillet far larger than its surfaces comes from a ball that does not fit (its centre line turns back on
    itself): a message instead of that surface."""
    P = np.vstack([np.asarray(x[6], dtype=np.float64) for x in surfs])
    size = float(np.linalg.norm(np.ptp(P, axis=0)))
    Q = np.asarray(f[6], dtype=np.float64)
    if not np.isfinite(Q).all() or float(np.linalg.norm(Q - P.mean(axis=0), axis=1).max()) > 20.0 * size:
        raise ValueError("the ball does not fit between the surfaces (try a smaller radius or the other sides)")


def _reversed_crv(c):
    from .curveedit import _reverse_curve
    return _reverse_curve(c)


def orient_rails(sc, profiles, rails):
    """The picked curves' own directions do not matter to Rail Surface: one rail runs from the end at the generation
    curve, the second rail runs the way of the first, and each generation curve from rail 1 to rail 2 (the core turns
    a generation curve round without its knots). Inputs that already run so are returned as they are."""
    def ends(c):
        return [np.array(sc.curve_eval(c, c[1][i], 0)[0]) for i in (c[0], -c[0] - 1)]

    def dist(c, p):
        return float(np.linalg.norm(np.array(sc.curve_closest(c, tuple(map(float, p)))[1]) - p))

    def frac(c, p):
        u = float(sc.curve_closest(c, tuple(map(float, p)))[0])
        a, b = float(c[1][c[0]]), float(c[1][-c[0] - 1])
        return (u - a) / ((b - a) or 1.0)
    profiles, rails = list(profiles), list(rails)
    r0, r1 = ends(rails[0])
    size = float(np.linalg.norm(r1 - r0))
    if len(rails) == 1:
        if size > 0 and dist(profiles[0], r1) < dist(profiles[0], r0) - 1e-6 * size:
            rails[0] = _reversed_crv(rails[0])
        return profiles, rails
    for i, c in enumerate(profiles):
        a, b = ends(c)
        if dist(rails[0], a) + dist(rails[1], b) > dist(rails[0], b) + dist(rails[1], a) + 1e-9 * size:
            profiles[i] = c = _reversed_crv(c)
    if all(np.linalg.norm(np.subtract(*ends(c))) <= 1e-6 * (float(np.ptp(np.array(c[2]), axis=0).max()) or 1.0) for c in rails):
        # two closed rails: a generation curve at their seam is at fraction 0 as well as 1 of each, which says nothing about their way. The way round in
        # which the points lie nearer to the first rail's, both seen from their middles
        def ring(c):
            Q = np.array([sc.curve_eval(c, c[1][c[0]] + (c[1][-c[0] - 1] - c[1][c[0]]) * i / 48.0, 0)[0] for i in range(48)])
            return Q - Q.mean(axis=0)
        i0 = [int(round(48.0 * frac(r, ends(profiles[0])[j]))) for j, r in enumerate(rails)]
        A, B = (np.roll(ring(r), -i, axis=0) for r, i in zip(rails, i0))
        if float(np.linalg.norm(A - np.roll(B[::-1], 1, axis=0))) < float(np.linalg.norm(A - B)) * (1.0 - 1e-6):
            rails[1] = _reversed_crv(rails[1])
        return profiles, rails
    # where each generation curve meets the two rails: the same fractions when the rails run the same way
    f = []
    for c in profiles:
        a, b = ends(c)
        f.append((frac(rails[0], a), frac(rails[1], b)))
    same, turned = sum(abs(x - y) for x, y in f), sum(abs(x - 1.0 + y) for x, y in f)
    if abs(same - turned) < 0.2 * len(f):       # generation curves near the rails' middle: the rails' own ends
        s0, s1 = ends(rails[1])
        same = float(np.linalg.norm(s0 - r0) + np.linalg.norm(s1 - r1))
        turned = float(np.linalg.norm(s1 - r0) + np.linalg.norm(s0 - r1))
    if turned < same:
        rails[1] = _reversed_crv(rails[1])
    return profiles, rails


def compatible_rails(sc, a, b):
    """Two non-rational rails of different degree or knots brought to one degree and one knot vector (exact: degree
    raised, knots inserted), so the core interpolates the sections on them as it does for Alias' rails; its dense
    sweep for other rails left the second rail by up to 0.2 mm. Rails with the same structure are unchanged."""
    if a[3] is not None or b[3] is not None:
        return a, b

    def unit(c):
        k = [float(x) for x in c[1]]
        return (c[0], [(x - k[0]) / (k[-1] - k[0]) for x in k], c[2], c[3])
    ua, ub = unit(a), unit(b)
    if ua[0] == ub[0] and len(ua[1]) == len(ub[1]) and all(abs(x - y) < 1e-9 for x, y in zip(ua[1], ub[1])):
        return a, b
    d = max(ua[0], ub[0])
    ua, ub = (unit(sc.curve_change_degree(c, d)[0]) if c[0] < d else c for c in (ua, ub))

    def missing(c, o):
        """knots of o that c lacks (with their multiplicity)"""
        have, out = [x for x in c[1][d + 1:-d - 1]], []
        for x in o[1][d + 1:-d - 1]:
            j = next((j for j, y in enumerate(have) if abs(x - y) < 1e-9), None)
            if j is None:
                out.append(x)
            else:
                del have[j]
        return out
    ma, mb = missing(ua, ub), missing(ub, ua)
    for t in ma:
        ua = unit(sc.curve_insert_knot(ua, t))
    for t in mb:
        ub = unit(sc.curve_insert_knot(ub, t))
    return ua, (ub[0], list(ua[1]), ub[2], ub[3])


def rail_parallel(sc, prof, rail, end_scale=1.0, tp=None):
    """Alias' Rail Sweep Mode Parallel (2027 help: one rail, the generation curve keeps its original orientation):
    S(u, v) = R(v) + (C(u) - R(t*)) * s(v), t* the rail point nearest the profile's start, s from 1 to End Scale
    linear in v; exact (the rail's knots, the profile's knots and weights). U the profile, V the rail."""
    pd, pk, pp, pw = prof
    rd, rk, rp, rw = rail
    if rw is not None:
        raise ValueError("Sweep Mode Parallel: a rational rail is not supported")
    C = np.asarray(pp, dtype=np.float64)
    R = np.asarray(rp, dtype=np.float64)
    o = np.array(sc.curve_closest(rail, tuple(map(float, C[0])))[1] if tp is None else sc.curve_eval(rail, float(tp), 0)[0],
                 dtype=np.float64)              # tp: the rail pivot (Sweep Pivot On / Off Curve)
    nr = len(rp)
    t0, t1 = float(rk[rd]), float(rk[-rd - 1])
    g = np.array([sum(rk[j + 1:j + rd + 1]) / rd for j in range(nr)]) if rd > 0 else np.linspace(t0, t1, nr)
    sig = 1.0 + (float(end_scale) - 1.0) * (g - t0) / (t1 - t0)
    P = R[None, :, :] + (C - o)[:, None, :] * sig[None, :, None]
    w = None if pw is None else [float(pw[i]) for i in range(len(pp)) for _j in range(nr)]
    return (pd, rd, list(pk), list(rk), len(pp), nr, [tuple(map(float, q)) for q in P.reshape(-1, 3)], w)


def rail_twist(sc, S, rail, angle):
    """Alias' Rail Rotate Xform (2027 help: one generation curve, the total rotation along the rail, default 0):
    each section of the one-rail sweep S (U the profile, V the rail) turned about the rail's tangent at its point
    by angle (degrees) times the fraction along; the CV columns refitted on the rail's knots, the end sections
    exact, spans halved where the fit is off by more than the position tolerance (at most 64)."""
    from .curveedit import basis_matrix
    du, dv, ku, kv, nu, nv, pts, w = S
    if w is not None:
        raise ValueError("Rotate Xform: rational sweeps are not twisted")
    P = np.asarray(pts, dtype=np.float64).reshape(nu, nv, 3)
    t0, t1 = float(kv[dv]), float(kv[-dv - 1])
    ts = np.linspace(t0, t1, max(8 * nv, 41))
    N = basis_matrix(list(kv), dv, ts)
    Q = np.einsum('kj,ijc->kic', N, P)                   # stations x profile CVs
    r0, r1 = float(rail[1][rail[0]]), float(rail[1][-rail[0] - 1])

    def twist(q, t):
        f = (t - t0) / (t1 - t0)
        d = sc.curve_eval(rail, r0 + f * (r1 - r0), 1)
        o, a = np.array(d[0], dtype=np.float64), np.array(d[1], dtype=np.float64)
        a /= np.linalg.norm(a) or 1.0
        th = np.radians(angle) * f
        c, s_ = np.cos(th), np.sin(th)
        X = q - o
        return o + X * c + np.cross(a, X) * s_ + np.outer(X @ a, a) * (1 - c)
    out = np.empty_like(Q)
    for k_, t in enumerate(ts):
        out[k_] = twist(Q[k_], t)
    from .fflange import _tol
    tol = _tol()
    Y = out.reshape(len(ts), -1)
    inner = sorted(set(float(x) for x in kv[dv + 1:-dv - 1]))
    while True:                                 # end sections exact; spans halved until within the tolerance
        K = [t0] * (dv + 1) + inner + [t1] * (dv + 1)
        A = basis_matrix(K, dv, ts)
        n_ = A.shape[1]
        R = Y - np.outer(A[:, 0], Y[0]) - np.outer(A[:, -1], Y[-1])
        mid = np.linalg.lstsq(A[:, 1:-1], R, rcond=None)[0] if n_ > 2 else np.zeros((0, Y.shape[1]))
        C = np.vstack([Y[0], mid, Y[-1]])
        err = np.linalg.norm((A @ C - Y).reshape(len(ts), nu, 3), axis=2).max(axis=1)
        bounds = [t0] + inner + [t1]
        add = [0.5 * (b0 + b1) for b0, b1 in zip(bounds[:-1], bounds[1:])
               if np.any(err[(ts >= b0) & (ts <= b1)] > tol)]
        if not add or len(bounds) - 1 + len(add) > 64:
            break
        inner = sorted(inner + add)
        ts = np.union1d(ts, np.linspace(t0, t1, 8 * (len(inner) + dv + 1) + 1))
        Q = np.einsum('kj,ijc->kic', basis_matrix(list(kv), dv, ts), P)
        out = np.empty_like(Q)
        for k_, t in enumerate(ts):
            out[k_] = twist(Q[k_], t)
        Y = out.reshape(len(ts), -1)
    C = C.reshape(n_, nu, 3).transpose(1, 0, 2)
    return (du, dv, list(ku), K, nu, n_, [tuple(map(float, q)) for q in C.reshape(-1, 3)], None)


def _ball_side(sc, piece, surfs, sides):
    """For a fillet piece (U along, V across): the direction toward the rolling ball at the middle of its first
    contact row (the nearest input surface's normal times its side), or None."""
    du, dv, ku, kv, nu, nv, pts, _w = piece
    q = tuple(map(float, np.asarray(pts, dtype=np.float64).reshape(nu, nv, 3)[nu // 2, 0]))
    best = None
    for S, sd in zip(surfs, sides):
        try:
            u, v, d = sc.surface_closest(S, q)
            n = np.asarray(sc.surface_eval(S, [(u, v)])[1][0], dtype=np.float64)
        except ValueError:
            continue
        if best is None or d < best[0]:
            best = (d, float(sd) * n)
    return None if best is None else best[1]


def crown_surface(S, cr, near=None, inside=None, sc=None, skin=False):
    """Alias' Crown Options (Surface Tool Common Parameters, 2027 help: Crown Shape 1 = one centre CV row, degree 2)
    on a ruled surface (degree 1 with two CV rows across): the middle row of a degree 2 section is lifted along the
    ruled surface's normal so the surface's middle is the crown height off the ruling (Proportional: height = value x
    the ruling's length; Flip: the other side). Crown Shape s other than 1 (Alias 2023 help: "two central rows of
    CVs", closer to the edges below 1, to the centre above): degree 3, the two rows at min(s / 3, 1/2) and its mirror
    along the ruling (1/3, 2/3 at s = 1: the degree 2 section raised; both in the middle from s = 1.5), lifted 4/3
    of the height so the middle stays at the crown height. Crown Position p (-1 .. 1, 0 the middle): c = (1 + p) / 2;
    the rows at 2 f c and c + (1 - 2 f)(1 - c) (f the row place at p = 0); at shape 1 the section stays degree 2
    with its middle CV at c. All as Alias 2027.1 builds the G0 Chamfer fillet's crown (alias_check/CROWN_2027.md:
    the CVs equal to 1e-4 mm over shapes 0.1 .. 6 and positions -0.5 .. 1). Crown Type End (Multi-Surface Draft, Alias 2023 help:
    "The first CV follows the draft angle, and the height of the crown is measured from the last CV relative to the
    draft angle"): the section's CVs stay on the ruling except the last, set the crown height off it (near: a point
    on the curve's side, to tell the rows apart); with "rule" ALIAS2027 the crowned section of the draft's length turned
    about the curve until it leaves it at the draft angle (alias_check/DRAFT_2027.md, exact at shape 1, position 0; the
    others not recorded). inside: for a fillet's chamfer, the direction toward the rolling
    ball at the middle row; Alias lifts the crown away from it, toward the corner (Flip: toward the ball).
    sc given (Multi-Surface Draft, as Alias 2027.1, alias_check/DRAFT_2027.md): each CV's lift is along the ruled
    surface's normal (Su x Sv) at the closest point of the first row's CV on that row's curve (within 4e-4 mm of
    Alias; the CV polygon's normal was 0.25 mm off).
    skin (with sc): as Alias 2027.1's Skin (alias_check/SKIN_2027.md, exact): each CV's lift is against the normal (Su x Sv)
    halfway across at the CV's Greville parameter, Proportional times the ruling's width there square to Su."""
    du, dv, ku, kv, nu, nv, pts, w = S
    P = np.asarray(pts, dtype=np.float64).reshape(nu, nv, 3)
    W = None if w is None else np.asarray(w, dtype=np.float64).reshape(nu, nv)
    if dv == 1 and nv == 2:
        tr = False
    elif du == 1 and nu == 2:
        tr = True
        P = P.transpose(1, 0, 2)
        W = None if W is None else W.T
        du, dv, ku, kv = dv, du, kv, ku
    else:
        return S                                # not ruled: left as it is
    A, B = P[:, 0], P[:, 1]
    end = cr.get("type") == "END"
    swap = (end and near is not None
            and np.linalg.norm(B[0] - np.asarray(near)) < np.linalg.norm(A[0] - np.asarray(near)))
    if swap:                                    # the curve's row first
        A, B = B, A
    n_ = len(A)
    mid = 0.5 * (A + B)
    shape, pos = float(cr.get("shape", 1.0)), float(cr.get("position", 0.0))
    cubic = abs(shape - 1.0) > 1e-9
    c = 0.5 * (1.0 + min(max(pos, -1.0), 1.0))  # Alias: the section's middle at (1 + p) / 2 of the ruling
    if cubic:                                   # the two centre rows' places along the ruling (Alias 2027.1)
        f = min(max(shape, 0.0) / 3.0, 0.5)
        x1, x2 = 2.0 * f * c, c + (1.0 - 2.0 * f) * (1.0 - c)
    out = np.empty((n_, 4 if cubic else 3, 3))

    def normal_at(i):
        i0, i1 = max(i - 1, 0), min(i + 1, n_ - 1)
        nrm = np.cross((A[i1] - A[i0]) + (B[i1] - B[i0]), B[i] - A[i])
        ln = np.linalg.norm(nrm)
        return nrm / ln if ln > 1e-300 else np.zeros(3)
    if sc is not None and W is None:            # Alias' draft crown: the surface normal at the CV's closest point
        ca, cb = (du, list(ku), [tuple(map(float, q)) for q in A], None), (du, list(ku), [tuple(map(float, q)) for q in B], None)
        _exact = {}
        for i in range(n_):
            u = float(sc.curve_closest(ca, tuple(map(float, A[i])))[0])
            da = np.array(sc.curve_eval(ca, u, 1)[1])
            sv = np.array(sc.curve_eval(cb, u, 0)[0]) - np.array(sc.curve_eval(ca, u, 0)[0])
            nn = np.cross(da, sv)
            if np.linalg.norm(nn) > 1e-300 and float(nn @ normal_at(i)) > 0:
                _exact[i] = nn / np.linalg.norm(nn)
            elif np.linalg.norm(nn) > 1e-300:
                _exact[i] = -nn / np.linalg.norm(nn)
        _poly = normal_at

        def normal_at(i):                       # noqa: F811 (the draft's rule replaces the polygon normal)
            return _exact.get(i, _poly(i))
    widths = {}
    if skin and W is None:
        ca, cb = (du, list(ku), [tuple(map(float, q)) for q in A], None), (du, list(ku), [tuple(map(float, q)) for q in B], None)
        _lift = {}
        for i in range(n_):
            g = min(max(sum(ku[i + 1:i + du + 1]) / du, ku[du]), ku[len(ku) - du - 1])
            a0, a1 = (np.array(x) for x in sc.curve_eval(ca, float(g), 1)[:2])
            b0, b1 = (np.array(x) for x in sc.curve_eval(cb, float(g), 1)[:2])
            su, sv = 0.5 * (a1 + b1), b0 - a0
            nn = -np.cross(su, sv)
            if np.linalg.norm(nn) > 1e-300:
                _lift[i] = nn / np.linalg.norm(nn)
                widths[i] = float(np.linalg.norm(nn) / np.linalg.norm(su))
        _before = normal_at

        def normal_at(i):                       # noqa: F811 (the skin's rule)
            return _lift.get(i, -_before(i))
    sgn = -1.0 if inside is not None and float(normal_at(n_ // 2) @ np.asarray(inside, dtype=np.float64)) > 0 else 1.0
    for i in range(n_):
        across = B[i] - A[i]
        nrm = sgn * normal_at(i)
        width = widths.get(i, float(np.linalg.norm(across)))
        h = cr["value"] * width if cr["mode"] == "PROPORTIONAL" else cr["value"]
        if cr.get("flip"):
            h = -h
        if end and cr.get("rule") == "ALIAS2027":   # as Alias 2027.1 (alias_check/DRAFT_2027.md): the crowned section of the
            along = across / max(width, 1e-300)     # same chord, turned about the curve until it leaves it at the draft angle
            legs = [x * width for x in ((x1, x2) if cubic else (c,))]
            lift = 4.0 * h / 3.0 if cubic else 2.0 * h
            ln = math.hypot(legs[0], lift) or 1e-300
            cs_, sn = legs[0] / ln, lift / ln
            e1, e2 = along * cs_ - nrm * sn, along * sn + nrm * cs_
            out[i] = [A[i]] + [A[i] + e1 * x + e2 * lift for x in legs] + [A[i] + e1 * width]
        elif end:                               # Crown Type End: only the last CV off the ruling, by the height
            inner = ([A[i] + across * x1, A[i] + across * x2] if cubic else [A[i] + across * c])
            out[i] = [A[i]] + inner + [B[i] + nrm * h]
        elif cubic:                             # a cubic Bezier's middle is 3/4 of its centre CVs' lift
            out[i] = [A[i], A[i] + across * x1 + nrm * (4.0 * h / 3.0), A[i] + across * x2 + nrm * (4.0 * h / 3.0),
                      B[i]]
        else:
            out[i] = [A[i], A[i] + across * c + nrm * (2.0 * h), B[i]]   # a degree 2 Bezier's middle: half the lift
    if swap:                                    # back to the surface's own row order
        out = out[:, ::-1]
    if cubic:
        QW = None if W is None else np.stack([W[:, 0], (2 * W[:, 0] + W[:, 1]) / 3, (W[:, 0] + 2 * W[:, 1]) / 3,
                                              W[:, 1]], axis=1)
        dc = 3
    else:
        QW = None if W is None else np.stack([W[:, 0], 0.5 * (W[:, 0] + W[:, 1]), W[:, 1]], axis=1)
        dc = 2
    kv2 = [kv[0]] * (dc + 1) + [kv[-1]] * (dc + 1)
    if tr:
        out = out.transpose(1, 0, 2)
        QW = None if QW is None else QW.T
        return (dc, du, kv2, list(ku), out.shape[0], out.shape[1], [tuple(map(float, q)) for q in out.reshape(-1, 3)],
                None if QW is None else [float(x) for x in QW.reshape(-1)])
    return (du, dc, list(ku), kv2, out.shape[0], out.shape[1], [tuple(map(float, q)) for q in out.reshape(-1, 3)],
            None if QW is None else [float(x) for x in QW.reshape(-1)])


def _compute(spec):
    from . import sc
    curves = []
    for n in spec["curves"]:
        o = object_named(n)
        if o is None:
            raise ValueError(f"input curve {n} is missing")
        curves.append(curve_world(o))
    surfs = [surface_world(n) for n in spec.get("surfaces", [])]
    tool = spec["tool"]
    if "run" in spec:                           # a piece of a chain of curves built through (Chain Select, chainrun.py)
        from .chainrun import compute_build
        return compute_build(sc, spec, curves, surfs)
    if tool == "RAIL":
        nprof = spec.get("profiles", 1)
        if "inputs" in spec:                    # curves and surface edges in pick order (v0.98.0)
            curves = [rail_input_curve(it) for it in spec["inputs"]]
        onotes = []
        if spec.get("segments") or spec.get("rebuild"):
            from .surfopts import curve_part, rebuild_inputs
            curves = [curve_part(sc, c, *spec["segments"][str(k)]) if str(k) in (spec.get("segments") or {}) else c
                      for k, c in enumerate(curves)]
            curves = rebuild_inputs(sc, curves, spec.get("rebuild", ()), onotes)
        if spec.get("rule") == "ALIAS2027":         # (a closed curve's knots run past its ends: clamped, the same shape)
            from .blender_nurbs import clamp_curve
            curves = [clamp_curve(c) for c in curves]
        profiles, rails = orient_rails(sc, curves[:nprof], curves[nprof:])
        if len(rails) == 2 and nprof < 3:
            rails = list(compatible_rails(sc, *rails))
        S = None
        if spec.get("rule") == "ALIAS2027" and nprof < 3 and spec.get("sweep_mode") != "VIEW" and not spec.get("pivot") \
                and spec.get("fixed") != "GEN":     # as Alias 2027.1 (railrule.py); None: not recorded, built as before
            from . import railrule
            ro, ex = spec.get("rail_opts") or (0.5, False), spec.get("explicit")
            how = spec.get("transform") or ("NONPROP" if ro[1] else "SCALE")
            S = railrule.build(sc, profiles[:nprof], rails, float(ro[0]), how, float(spec.get("end_scale", 1.0)), float(spec.get("rotate", 0.0)),
                               spec.get("sweep_mode") == "PARALLEL",
                               ex and (ex["deg_gen"], ex["deg_path"], ex["spans_gen"], ex["spans_path"]))
        elif spec.get("gens") == "ALIAS2027" and nprof > 2 and spec.get("sweep_mode") != "VIEW" and not spec.get("explicit"):
            from . import railrule
            S = railrule.build_many(sc, profiles, rails, bool((spec.get("rail_opts") or (0.5, False))[1]), spec.get("sweep_mode") == "PARALLEL",
                                    float((spec.get("rail_opts") or (0.5, False))[0]))
        ruled = S is not None
        if ruled:
            pass
        elif len(rails) == 1:
            two = nprof >= 2                    # two generation curves: blended along the rail (Scale / Rotate Xform: one only)
            es = 1.0 if two else spec.get("end_scale", 1.0)

            def sweep(prof, rail):
                if spec.get("sweep_mode") == "PARALLEL" and rail[3] is None:
                    return rail_parallel(sc, prof, rail, es)
                if spec.get("sweep_mode") == "VIEW":
                    from .surfopts import rail_view
                    return rail_view(sc, prof, rail, spec["view_plane"], es)
                return sc.surface_rail1(prof, rail, es)
            if two:
                from .surfopts import rail1_two_gens
                ro = spec.get("rail_opts")
                S = rail1_two_gens(sc, sweep, profiles[:2], rails[0], float(ro[0]) if ro else 0.5)
            elif spec.get("pivot") or spec.get("fixed") == "GEN":
                from .surfopts import rail1_pivots
                S = rail1_pivots(sc, sweep, profiles[0], rails[0], spec)
            else:
                S = sweep(profiles[0], rails[0])
            if abs(spec.get("rotate", 0.0)) > 1e-12 and not two:
                S = rail_twist(sc, S, rails[0], float(spec["rotate"]))
        elif spec.get("transform") in ("ROTATE", "ROTATE_TRIM") and nprof == 1:
            from .surfopts import rail2_rotate      # Transform Control Rotate No Trim / Rotate & Trim (one generation curve)
            S, rnote = rail2_rotate(sc, profiles[0], rails[0], rails[1], spec["transform"] == "ROTATE_TRIM")
            if rnote:
                onotes.append(rnote)
        else:
            ro = spec.get("rail_opts")
            S = sc.surface_rail2_opts(profiles, rails[0], rails[1], float(ro[0]), bool(ro[1])) if ro else \
                sc.surface_rail2(profiles, rails[0], rails[1])
        if spec.get("explicit") and not ruled:              # Alias' Explicit Control: degree and spans per direction
            ex = spec["explicit"]
            S = explicit_rebuild(sc, S, along_dir(sc, S, profiles[0]), ex["deg_gen"], ex["deg_path"],
                                 ex["spans_gen"], ex["spans_path"])
        S, note = rail_continuity(sc, S, curves, spec)
        if len(rails) == 1 and nprof == 2:
            ends = [[np.array(c[2][e], dtype=np.float64) for e in (0, -1)] for c in profiles]
            size = max(float(np.linalg.norm(a - b)) for a, b in ends)
            if min(float(np.linalg.norm(a - b)) for a in ends[0] for b in ends[1]) <= 1e-6 * size:
                from .filletcheck import fold
                if fold(S, sc):
                    onotes.append("the surface folds where the two generation curves meet: pick the rail as the generation curve and these two as rails")
        note = "; ".join(onotes + ([note] if note else []))
        if len(rails) == 1 and nprof > 2 and not ruled:
            note = "; ".join(x for x in (note, "one rail: the first two generation curves are used") if x)
        return S, note
    if tool == "PROFILE":
        return _profile_piece(sc, curves, spec, surfs), ""
    if tool == "MIRROR":                        # Symmetric Modeling with history (surfedit.py)
        from .importing import TRIM_KEY
        from .surfedit import mirror_surface
        src = bpy.data.objects[spec["surfaces"][0]]
        loops = json.loads(src[TRIM_KEY])["loops"] if TRIM_KEY in src else None
        S, loops = mirror_surface(surfs[0], spec.get("plane", "Y"), loops)
        return S, "", loops if loops else UNTRIM
    if tool == "COMBINE":                       # Combine Surfaces with Create History (meshfit.py)
        from .meshfit import combine_build
        return combine_build(spec, surfs)
    if tool == "REFIT":                         # Refit Surfaces with Create History (meshfit.py)
        from .meshfit import refit_build
        return refit_build(spec, surfs)
    if tool == "FITSCAN":                       # Fit Scan with Create Metadata (meshfit.py)
        from .meshfit import fitscan_build
        return fitscan_build(spec, surfs)
    if tool == "SRFMESH":                       # Surface From Mesh (meshfit.py, quicksrf.py)
        from .meshfit import srfmesh_build
        return srfmesh_build(spec)
    if tool == "SUBDNURBS":                     # Surface From Subdiv (subdsurf.py)
        from .subdsurf import build
        return build(spec)
    if tool == "MESHCOLLAR":                    # Mesh Collar (meshtools.py)
        from .meshtools import collar_build
        return collar_build(spec, curves)
    if tool == "TUBE":                          # tubes made before v0.87.0
        return sc.surface_tube(curves[0], spec["radius"]), ""
    if tool == "TUBOFF":                        # Tubular Offset (tuboffset.py)
        from .tuboffset import compute_build
        return compute_build(sc, curves[0], surfs[0] if surfs else None, spec)
    if "joint" in spec:                         # Chain Select of Draft Type Normal, Accelerated Surface: the neighbours met exactly
        from .chainrun import called, joined
        out = list(_compute({k: v for k, v in spec.items() if k != "joint"}))
        out[0] = joined(sc, out[0], called(spec), spec["joint"], lambda p: _compute(p)[0])
        return tuple(out)
    if tool in ("DRAFT", "FLANGE") and "miter" in spec:      # Intersect Flanges: built without it, then ended at its neighbours
        from .draftcorner import intersect_flanges
        plain = {k: v for k, v in spec.items() if k not in ("miter", "miter_mode", "miter_rule")}
        S, note = _compute(plain)[:2]
        loops = None
        try:
            near = [p and (_compute({**{k: v for k, v in plain.items() if k != "edge"}, **p})[0], p["end"]) for p in spec["miter"]]
            S, loops, more = intersect_flanges(sc, S, near, spec.get("miter_mode") == "TRIM_CONVERT", spec.get("tol", 1e-5),
                                               bool(spec.get("single")), spec.get("miter_rule") == "ALIAS2027")
        except ValueError as e:
            more = f"Intersect Flanges: {e}"
        return S, "; ".join(x for x in (note, more) if x), loops or UNTRIM
    if tool == "DRAFT":
        if "edge" in spec:
            from .trimedge import curve
            crv = curve(spec["surfaces"][0], spec["edge"])
            if crv[3] is not None and spec.get("fit") == "ALIAS":   # an edge of a cylinder, cone ...: as a curve
                from .curves import polynomial                      # object is kept (the core's refit of rational
                crv = polynomial(crv, 3e-5)                         # curves was 0.05 mm off)
        else:
            crv = curves[0]
        crv, vary = _draft_input(sc, crv, spec, lambda a: a)
        if spec.get("picked_vector"):           # Draft Vector Picked: the construction vector's present direction while it exists
            from .curveedit import picked_vector_axis
            try:
                spec = {**spec, "pull": [float(x) * spec.get("pull_way", 1.0) for x in picked_vector_axis(spec["picked_vector"])]}
            except ValueError:
                pass
        steep = []
        bound = surface_world(spec["bound"]) if spec.get("bound") else None
        length = spec["length"]
        if bound is not None:                   # To Surface: built long, then cut back to the bounding surface
            cp = np.array(crv[2], dtype=np.float64)
            tp = np.array(bound[6], dtype=np.float64)
            length = 3.0 * (float(np.linalg.norm(tp.max(axis=0) - tp.min(axis=0)))
                            + float(np.linalg.norm(tp.mean(axis=0) - cp.mean(axis=0)))
                            + float(np.linalg.norm(cp.max(axis=0) - cp.min(axis=0))))

        ex = spec.get("explicit") or {}
        ex_alias = "span_mode" in ex            # Explicit Control as Alias 2027.1 (v0.304.0): in the fit itself
        rot3d = spec.get("rot") == "3D"         # drafts made before v0.304.0: 2D Rotation (their old build)
        off = None                              # Length Mode Projected from an edge: the distance from its surface
        if spec.get("away") and bound is None:
            off = (surfs[0], abs(length) * math.cos(math.radians(spec["angle"])), spec["away"])

        def one(pull):
            S_ = None
            if spec.get("refit") and vary is None and off is None and (crv[3] is None or all(abs(float(x) - 1.0) < 1e-12 for x in crv[3])):
                from .draftrefit import radial_refit
                from .units import mm_per_unit
                try:
                    return radial_refit(sc, crv, pull, spec["angle"], length, spec["side"], 1.0 / mm_per_unit())
                except ValueError as e:
                    steep.append(f"without Refit ({e})")
            if spec.get("fit") == "ALIAS":      # drafts made before v0.183.0 keep the old build
                if ex_alias:
                    mx = ex["span_mode"] != "EXPLICIT"
                    S_ = draft_alias(sc, crv, pull, spec["angle"], length, spec["side"],
                                     max_spans=int(ex["max_spans"]) if mx else 256, degree=ex["degree"],
                                     spans=1 if mx else int(ex["spans"]), refine=mx, v_degree=ex["v_degree"],
                                     rot3d=rot3d, radial=bool(spec.get("radial")), vary=vary, away=off)
                else:
                    S_ = draft_alias(sc, crv, pull, spec["angle"], length, spec["side"], rot3d=rot3d, vary=vary, away=off,
                                     radial=bool(spec.get("radial")))
            if S_ is None:
                S_ = sc.surface_draft(crv, tuple(pull), spec["angle"], length, spec["side"])
            if bound is not None:
                S_ = draft_to_bound(sc, S_, bound)
            return S_
        S = one(spec["pull"])
        if spec.get("single"):                  # Double Sided + Single Surface: one surface through both sides
            S = _draft_single(S, one([-c for c in spec["pull"]]))
        note = "; ".join(dict.fromkeys(steep))
        rational = crv[3] is not None and any(abs(float(x) - 1.0) > 1e-12 for x in crv[3])
        done = ex_alias and spec.get("fit") == "ALIAS" and not rational     # draft_alias made it
        if ex_alias and not done and ex["span_mode"] == "EXPLICIT":   # rational curves: refit to the spans
            S = explicit_rebuild(sc, S, along_dir(sc, S, crv), ex["degree"], ex["v_degree"], int(ex["spans"]), 1)
        elif spec.get("explicit") and not done:  # Explicit Control (Maximum, older drafts): fewest spans within tol
            S, note = fewest_spans(sc, S, along_dir(sc, S, crv), ex["degree"], ex["v_degree"], ex["max_spans"],
                                   ex["tol"])
        if spec.get("crown"):
            S = crown_surface(S, spec["crown"], near=crv[2][0], sc=sc)
        return S, note
    if tool == "FLANGE":
        if "edge" in spec:                      # Multi-Surface Draft Type Normal from a surface edge
            from .curves import polynomial
            from .trimedge import curve
            crv = curve(spec["surfaces"][0], spec["edge"])
            if crv[3] is not None:              # as the DRAFT type above
                crv = polynomial(crv, 3e-5)
        else:
            crv = curves[0]
        crv, vary = _draft_input(sc, crv, spec, lambda a: 90.0 - np.abs(a))
        as_alias = spec.get("rule") == "ALIAS2027"          # (Type Normal since 2026-12-26; without it the core's flange as before)
        if vary or as_alias:
            from .pointedge import beside
            sc = beside(sc, spec, crv)

            def direction(p, tg, ang):
                cu, cv, _d = sc.surface_closest(surfs[0], tuple(map(float, p)))
                n = np.array(sc.surface_eval(surfs[0], [(cu, cv)])[1][0])
                o = np.cross(n, tg)
                return o / np.linalg.norm(o) * spec["side"] * math.cos(ang) + n * math.sin(ang)
            S = draft_alias(sc, crv, (0.0, 0.0, 1.0), spec["angle"], spec["length"], 1.0, vary=vary, direction=direction,
                            away=(surfs[0], abs(spec["length"]) * math.sin(math.radians(abs(spec["angle"]))), spec["away"]) if spec.get("away") else None)
            if not as_alias:
                return S, ""
            S = S or sc.surface_flange(crv, surfs[0], spec["angle"], spec["length"], spec["side"])
            return crown_surface(S, spec["crown"], near=crv[2][0], sc=sc) if spec.get("crown") else S, ""
        return sc.surface_flange(crv, surfs[0], spec["angle"], spec["length"], spec["side"]), ""
    if tool == "FFLANGE":
        return _fillet_flange(sc, curves[0], surfs[0], spec), ""
    if tool == "TFLANGE":
        if "edge" in spec:                      # a picked surface edge
            from .trimedge import rolled
            curves = [rolled(spec["surfaces"][0], spec["edge"])[0]]
        return _tube_flange(sc, curves[0], surfs[0], spec), ""
    if tool == "VAROFFSET":
        s, (su, sv), dev = surface_offset_fit(surfs[0], tuple(spec["corners"]), spec["tolerance"], old=spec.get("rule") != "ALIAS2027B")
        notes = offset_folds(spec, surfs[0], spec["corners"]) + ([f"{su} x {sv} spans, deviation {dev * 1000 * _unit_m():.3g} mm"] if dev > spec["tolerance"] else [])
        if creased(surfs[0]):
            notes.append(CREASED_LATER)
        return s, "; ".join(notes), offset_trim(spec, surfs[0], s)
    if tool == "OFFSETWALL":                              # Surface Offset's Create Wall
        s, _sp, _dev = surface_offset_fit(surfs[0], spec["distance"], spec["tolerance"],
                                          edge_accuracy=spec.get("edge_accuracy", False),
                                          mode=spec.get("mode", "AUTOMATIC"), explicit=spec.get("explicit"),
                                          old=spec.get("rule") != "ALIAS2027B")
        return offset_wall(sc, surfs[0], s, spec["edge"]), ""
    if tool == "FEATUREMOD":                              # Object Edit > Feature Modifier (trims at the same (u, v))
        from .featuremod import compute
        from .importing import TRIM_KEY
        o = object_named(spec["own"])
        r = compute(spec, spec["own"])
        if r[3] is not None:                              # Shrink to Trim: the trims in the shrunk surface's (u, v)
            return r[1], r[2], r[3]
        return r[1], r[2], json.loads(o[TRIM_KEY])["loops"] if o is not None and TRIM_KEY in o else UNTRIM
    if tool == "FDESIGN":                                 # Object Edit > FDesign (trims at the same (u, v))
        from .fdesign import compute
        r = compute(spec)
        return r[0], r[1], r[2] or UNTRIM
    if tool == "OBJOFFSET":                               # Object Edit > Offset
        from .objoffset import crease_piece, crease_places, offset_surface, offset_surface_nuv
        from .importing import TRIM_KEY                   # (trims at the same (u, v), as Alias; Surface Offset: the foot)
        o = object_named(spec["surfaces"][0])

        def offset_any(S):
            if spec.get("normal_mode") == "NUV":
                return offset_surface_nuv(S, spec["distance"])
            return offset_surface(S, spec["distance"], spec.get("fit"), spec.get("max_factor"), spec.get("halve") == "ERROR")
        if spec.get("piece") is not None:                 # one side of a crease (Alias cuts there)
            own, loops = crease_piece(surfs[0], spec["creases"], spec["piece"], json.loads(o[TRIM_KEY])["loops"] if o is not None and TRIM_KEY in o else None)
            s, _dev = offset_any(own)
            return s, "; ".join(offset_folds(spec, own, spec["distance"])), loops or UNTRIM
        s, _dev = offset_any(surfs[0])
        notes = offset_folds(spec, surfs[0], spec["distance"]) + ([CREASED_LATER + ": Query Edit cuts it there"] if any(crease_places(surfs[0])) else [])
        return s, "; ".join(notes), json.loads(o[TRIM_KEY])["loops"] if o is not None and TRIM_KEY in o else UNTRIM
    if tool == "OFFSET":
        if spec.get("tolerance") is None:                 # surfaces made before v0.33: the old fit
            return sc.surface_offset(surfs[0], spec["distance"]), ""
        s, (su, sv), dev = surface_offset_fit(surfs[0], spec["distance"], spec["tolerance"],
                                              edge_accuracy=spec.get("edge_accuracy", False),
                                              mode=spec.get("mode", "AUTOMATIC"), explicit=spec.get("explicit"),
                                              old=spec.get("rule") != "ALIAS2027B", rational=not spec.get("keep"))
        notes = offset_folds(spec, surfs[0], spec["distance"]) + ([f"{su} x {sv} spans, deviation {dev * 1000 * _unit_m():.3g} mm"] if dev > spec["tolerance"] else [])
        if creased(surfs[0]):
            notes.append(CREASED_LATER)
        for nb, ea, eb, rev in spec.get("keep", []):      # Keep Continuity with the neighbours' offsets
            Nb = surfs[spec["surfaces"].index(nb)]
            o = surface_offset_fit(Nb, spec["distance"], spec["tolerance"],
                                   edge_accuracy=spec.get("edge_accuracy", False),
                                   mode=spec.get("mode", "AUTOMATIC"), explicit=spec.get("explicit"),
                                   old=spec.get("rule") != "ALIAS2027B", rational=False)[0]
            s, done = keep_continuity(sc, s, ea, o, eb, rev)
            if not done:
                notes.append(f"Keep Continuity: the offsets' edges with {nb} are not compatible")
        return s, "; ".join(notes), offset_trim(spec, surfs[0], s)
    if tool == "FILLET":
        fnotes = []
        f, ua, ub = fillet_call(sc, surfs[0], surfs[1], spec, spec["side_a"], spec["side_b"], fnotes)
        _check_size(f, surfs)
        if not spec.get("flow"):                # (the core ends it at the trims otherwise)
            f, ua, ub = clip_to_trims(sc, f, ua, ub, input_loops(spec, 0), input_loops(spec, 1))
        f = _transposed(f)                      # as Alias: U along the fillet, V across
        if spec.get("crown"):                   # Crown Options (G0 Chamfer, variable): as the sets' fillet
            f = crown_surface(f, spec["crown"], inside=_ball_side(sc, f, surfs[:2], [spec["side_a"], spec["side_b"]]))
        if spec.get("along_degree") and spec["along_degree"] < f[0]:
            g, dev = sc.surface_change_degree(f, "u", spec["along_degree"])   # Round: the edge's degree
            if dev <= spec.get("tol", 0.0):
                f = g
        return f, "; ".join(fnotes), None, {spec["surfaces"][0]: ua, spec["surfaces"][1]: ub}
    if tool == "FILLETSET":
        res = _fillet_sets_cached(sc, spec, surfs)
        k = spec["piece"]
        if k >= len(res):
            raise ValueError(f"the fillet has {len(res)} surfaces now (this was number {k + 1})")
        _check_size(res[k][0], surfs)
        piece = _transposed(res[k][0])
        if spec.get("crown"):                   # Crown Options (G0 Chamfer): a ruled chamfer gets its crown,
            sides = list(spec.get("sides_a", [])) + list(spec.get("sides_b", []))     # toward the corner (Alias)
            piece = crown_surface(piece, spec["crown"], inside=_ball_side(sc, piece, surfs, sides))
        return piece, _sets_cache["notes"].get(k, ""), None, set_contacts(spec, res, k)
    if tool == "COPYSURF":
        return surfs[0], ""
    if tool == "BALLCORNER":                    # Ball Corner (ballcorner.py)
        from .ballcorner import compute_build as ball_corner_build
        return ball_corner_build(sc, surfs, spec)
    if tool == "CORNERBLEND":                   # Corner Blend (cornerblend.py)
        from .cornerblend import compute_build as corner_blend_build
        return corner_blend_build(sc, surfs, spec)
    if tool == "ACCEL":                         # Accelerated Surface (accelsurf.py)
        from .accelsurf import compute_build as accel_build
        return accel_build(sc, curves, surfs, spec)
    if tool == "FILLETFLANGE":
        from .fflange import compute_build as fillet_flange_build
        return fillet_flange_build(sc, curves, surfs, spec)
    if tool == "PANELGAP":
        from .panelgap import panel_gap
        from .surfedit import line_uv
        uv = line_uv(spec, curves[0], surfs[0])
        from .pointedge import beside
        pieces, cuts, _worst = panel_gap(beside(sc, spec, curves[0]), surfs[0], uv, spec["gap"], spec["center_radius"], spec["form"], spec["length"],
                                         spec.get("down", 1.0), center=spec.get("center", False),
                                         flip_gap=spec.get("flip_gap", False), closeout=spec.get("closeout", False),
                                         sides=spec.get("sides"), smooth=spec.get("smooth", False))
        contacts = None
        if spec.get("retrim"):
            sides = spec.get("retrim_sides", {})
            contacts = {name: cuts[sides.get(name, 1.0)] for name in spec["retrim"]}
            contacts["_keep_away"] = tuple(map(float, sc.surface_eval(surfs[0], [tuple(uv[len(uv) // 2])])[0][0]))
        if pieces[spec["piece"]][1] is None:
            raise ValueError("the flange's length is 0")
        return pieces[spec["piece"]][1], "", None, contacts
    if tool == "SYMFILLETLINE":
        from .symfillet import symmetric_fillet_line
        from .surfedit import line_uv
        uv = line_uv(spec, curves[0], surfs[0])
        lnotes = []
        F, uvb, uva, (r0, r1) = symmetric_fillet_line(sc, surfs[0], uv, surfs[1], spec.get("section", "G2_CURVATURE"),
                                                       spec.get("form", 0.5), spec.get("flip", False),
                                                       curvature=spec.get("curvature", "BOTH"),
                                                       rng=spec.get("range"), explicit=spec.get("explicit"), touch=spec.get("touch", False), notes=lnotes, g3=spec.get("g3", False))
        return F, "; ".join(lnotes), None, {spec["surfaces"][0]: uva, spec["surfaces"][1]: uvb}
    if tool == "PROFILEBLEND":
        from .profileblend import continuity_note, joined_profiles, off_profiles, profile_blend
        from .trimedge import is_trim, sides as blend_sides
        a, b = ((spec["surfaces"][i], spec["edge_" + x]) for i, x in ((0, "a"), (-1, "b")))
        profs = joined_profiles(sc, spec, curves)

        def off_note(S):                        # (one span made of several does not go through the profile, as Alias')
            far = off_profiles(sc, S, profs) if spec.get("one_span") else None
            return "" if far is None else f", one span across, {far * 1000 * _unit_m():.3g} mm from the profile"
        if spec.get("run_a") or spec.get("run_b"):         # Chain Select: a side of several surfaces joined tangentially
            from .profileblend import run_note
            from .trimedge import side as blend_side
            runs = [[(surface_world(n), e, r) for n, e, r in spec[k]] if spec.get(k) else None for k in ("run_a", "run_b")]
            A, B = ((rn, None) if rn else blend_side(*x) for rn, x in zip(runs, (a, b)))
            S, su, _dev = profile_blend(sc, *A, *B, profs, spec.get("ca", "G1"), spec.get("cb", "G1"),
                                         spec.get("tol", 1e-5), 31 * max(len(rn or ()) for rn in runs), explicit=spec.get("explicit"), rule=spec.get("rule"),
                                         single=bool(spec.get("one_span")))
            note = [run_note(sc, [X for X, _e, _r in rn], S, side) if rn else continuity_note(sc, a, b, S, only=side)
                    for rn, side in zip(runs, ("V0", "V1"))]
            return S, f"{su} span(s) along, " + ", ".join(x for x in note if x) + off_note(S)
        A, B = blend_sides(*a, *b)
        tol, stations = spec.get("tol", 1e-5), 31
        if is_trim(a[1]) or is_trim(b[1]):      # a trim edge may have many spans: closer stations, its tangents followed too
            most = max(len(set(M[2 if e[0] == "V" else 3])) - 1 for M, e in (A, B))
            tol, stations = 0.1 * tol, max(61, 8 * most + 5)
        S, su, _dev = profile_blend(sc, *A, *B, profs, spec.get("ca", "G1"), spec.get("cb", "G1"), tol, stations,
                                     explicit=spec.get("explicit"), rule=spec.get("rule"), single=bool(spec.get("one_span")))
        return S, f"{su} span(s) along, " + continuity_note(sc, a, b, S) + off_note(S)
    if tool == "BRIDGEFILLET":
        ex = spec.get("explicit") or (5, 5, 24)
        f, ua, uc, r0, r1 = sc.surface_fillet_bridge(surfs[0], surfs[1], surfs[2], *spec["sides"], spec.get("tol", 0.0),
                                                       int(ex[0]), int(ex[1]), int(ex[2]), extend=spec.get("ends"), **held(spec))
        F = _transposed(f)
        if spec.get("range"):
            F = clip_along_u(sc, F, *spec["range"])
        past = bridge_past(sc, F, surfs[1], r1)
        return (F, f"radius {r0 * 1000 * _unit_m():.4g} .. {r1 * 1000 * _unit_m():.4g} mm" + (f"; {past} {spec['surfaces'][1]}" if past else ""), None,
                {spec["surfaces"][0]: ua, spec["surfaces"][2]: uc})
    if tool == "SYMFILLET":
        half, ua = symmetric_fillet(sc, surfs[0], spec["plane"], spec["radius"], spec["side"], spec["side_m"],
                                    spec.get("section", "G1_TANGENT"), spec.get("form", 0.5), spec.get("within"))
        return half, "", None, {spec["surfaces"][0]: ua}
    if tool == "PLANAR":
        if "inputs" in spec:                    # curves and surface edges
            curves = [rail_input_curve(it) for it in spec["inputs"]]
        if spec.get("offset"):                  # Extrude's end cap: the profile moved by the extrusion vector
            v = tuple(map(float, spec["offset"]))
            curves = [(c[0], c[1], [tuple(p[i] + v[i] for i in range(3)) for p in c[2]], c[3]) for c in curves]
        return _planar(sc, curves, spec.get("rule"), _planar_open_mm(spec.get("inputs", ())))
    if tool == "EXTRUDE":
        return sc.surface_extrude(curves[0], tuple(spec["vector"])), ""
    if tool == "EXTRUDEPATH":                   # Alias' Extrude along a path (v0.253.0)
        return extrude_along_path(sc, curves[0], curves[1], spec.get("style", "TUBE"), spec["tol"]), ""
    if tool == "REVOLVE" and spec.get("periodic"):
        return _revolve_periodic(sc, curves[0], spec["origin"], spec["axis"], spec["sweep"], *spec["periodic"]), ""
    if tool == "REVOLVE":
        if spec.get("rational"):                # Alias' Rational construction setting: exact circles
            if spec.get("rule") != "ALIAS2027":     # (from before 2026-12-26: always degree 2)
                S = _revolve_rational(curves[0], spec["origin"], spec["axis"], spec["sweep"])
            elif spec["degree"] < 2:            # Alias: one chord, not rational
                S = sc.surface_revolve(curves[0], tuple(spec["origin"]), tuple(spec["axis"]), spec["sweep"], 1, 1)
            else:
                S = _revolve_rational(curves[0], spec["origin"], spec["axis"], spec["sweep"], spec["degree"], spec.get("pitch", 0.0),
                                      spec.get("start", 0.0))
                spec = {**spec, "pitch": 0.0}
        else:
            S = sc.surface_revolve(curves[0], tuple(spec["origin"]), tuple(spec["axis"]), spec["sweep"],
                                   spec["degree"], spec["spans"])
        if spec.get("start", 0.0) or spec.get("pitch", 0.0):
            S = _revolve_segment(S, spec)
        return S, ""
    if tool == "SKIN":
        if "inputs" in spec:                    # curves and surface edges in pick order
            from .surfopts import skin_inputs
            from .trimedge import in_line
            curves = skin_inputs(sc, spec["inputs"], in_line(spec["inputs"]))
        if spec.get("chains"):                  # Chain Select: each input a run of tangent curves, joined exactly
            from .curveedit import _reverse_curve
            from .surfopts import join_exact
            cmap = dict(zip(spec["curves"], curves))
            runs = [[_reverse_curve(cmap[n]) if r else cmap[n] for n, r in ch] for ch in spec["chains"]]
            if "piece" in spec:                 # as Alias 2027.1: a surface between any two joints
                from .surfopts import skin_chain_parts
                parts = skin_chain_parts(sc, *runs)
                if spec["piece"] >= len(parts):
                    raise ValueError(f"the chains give {len(parts)} surfaces now (this was number {spec['piece'] + 1})")
                curves = list(parts[spec["piece"]])
            else:
                curves = [join_exact(sc, r) for r in runs]
        if spec.get("closed"):                  # Topology Closed as one periodic surface
            from .surfopts import skin_closed
            return skin_closed(sc, curves)
        if any(x in spec for x in ("flow", "range", "explicit", "bezier")):
            from .surfopts import skin_build
            return skin_build(sc, curves, spec)
        from .surfopts import skin_open
        S = skin_open(sc, curves, spec)
        if spec.get("crown"):
            S = crown_surface(S, spec["crown"], sc=sc, skin=True) if spec.get("rule") == "ALIAS2027" else crown_surface(S, spec["crown"])
        return S, ""
    if tool == "SQUARE":
        if "inputs" in spec:                    # curves and surface edges in pick order (v0.266.0)
            curves = [rail_input_curve(it) for it in spec["inputs"]]
        onotes = []
        if spec.get("rebuild"):
            from .surfopts import rebuild_inputs
            curves = rebuild_inputs(sc, curves, spec["rebuild"], onotes)
        s, gap = sc.surface_square(curves, spec.get("min_degree", 3))
        if spec.get("corners") == "NEAREST" and gap > 0.0:      # (without it the core's first choice of what lies beside Boundary 1)
            s, gap = _square_nearest(sc, curves, spec.get("min_degree", 3), s, gap)
        from . import squarerule
        blended = squarerule.covers(s, spec, {})
        if blended:
            s = squarerule.coons(s, _square_pair(sc, s, curves), spec.get("blend_13", 0.5), spec.get("blend_24", 0.5))
        if spec.get("explicit"):                # Alias' Explicit Control: U (along boundary 1) / V degree, spans
            ex = spec["explicit"]
            exact = None
            if blended:
                exact = squarerule.explicit(s, edge_along(sc, s, curves[0]), ex["deg_u"], ex["deg_v"], ex["spans_u"], ex["spans_v"])
            s = exact or snap_knots(explicit_rebuild(sc, s, along_dir(sc, s, curves[0]), ex["deg_u"], ex["deg_v"],
                                                     ex["spans_u"], ex["spans_v"]))
            spec = {**spec, "max_new_spans": 0}  # Alias: the Continuity Options only without Explicit Control
        s, notes = square_continuity(sc, s, curves, spec)
        notes = onotes + notes
        if spec.get("explicit"):
            from .units import mm_per_unit
            dev = 0.0
            for c in curves:
                a, b = c[1][c[0]], c[1][-c[0] - 1]
                for t in range(9):
                    q = sc.curve_eval(c, a + (b - a) * t / 8.0, 0)[0]
                    dev = max(dev, sc.surface_closest(s, tuple(q))[2])
            if dev * mm_per_unit() > 0.01:
                notes.append(f"the boundaries are met within {dev * mm_per_unit():.3g} mm (Explicit Control)")
        if gap > 1e-9:
            notes.insert(0, f"corner gap {gap:.3g}")
        return s, "; ".join(notes)
    if tool == "FILL":                          # Fill Surface (fillsurface.py)
        from .fillsurface import compute_build as fill_build
        return fill_build(sc, spec)
    if tool == "MULTIBLEND3":
        from .multiblend_n import patches_of, sides_of
        from .trimedge import with_ribbons
        sides = (sides_of(sc, *with_ribbons(spec["items"], curves, spec["surfaces"]), spec.get("chain"), spec.get("narrow", 1e-6)) if "items" in spec
                 else list(zip(surfs, spec["edges"])))
        patches, _star = patches_of(sc, sides, split=spec.get("split", "PARAMETER"), tol=spec.get("gap"),
                                    star_height=spec.get("star_height", 0.0),
                                    star_shift=tuple(spec.get("star_shift", (0.0, 0.0))),
                                    star_view=spec.get("star_view"), split_at=spec.get("split_at"),
                                    seam_g2=bool(spec.get("seam_g2")), edge_g2=bool(spec.get("edge_g2")),
                                    inner_g2=bool(spec.get("inner_g2")), shape_factor=spec.get("shape", 1.0),
                                    cross_variation=bool(spec.get("cross_variation")), two_g2=bool(spec.get("two_g2")))
        if spec["piece"] >= len(patches):
            raise ValueError("the hole has fewer sides now")
        return patches[spec["piece"]], ""
    if tool == "MULTIBLEND":
        from .multiblend import multi_blend
        from .multiblend_n import sides_of
        from .trimedge import with_ribbons
        sides = (sides_of(sc, *with_ribbons(spec["items"], curves, spec["surfaces"]), spec.get("chain"), spec.get("narrow", 1e-6)) if "items" in spec
                 else list(zip(surfs, spec["edges"])))
        if len(sides) != 4:
            raise ValueError(f"Single Surface needs four sides (here {len(sides)})")
        R, spans, worst, corner, gap, _sides, curv = multi_blend(
            sc, sides, (spec.get("degree", 3), spec.get("degree_v", spec.get("degree", 3))), spec.get("tol", 0.1),
            spec.get("max_spans", 8), spec.get("continuity", "G1"))
        note = f"{len(set(R[2])) - 1} x {len(set(R[3])) - 1} spans, tangent within {worst:.3g} deg"
        if curv is not None:
            note += f", curvature within {curv * 100:.2g}%"
        if corner > max(worst, spec.get("tol", 0.1)) + 1e-6:
            note += f", {corner:.3g} deg at a corner (the surfaces are not tangent to each other there)"
        if gap > 1e-6:
            note += f", corner gap {gap:.3g}"
        return R, note
    raise ValueError(f"unknown tool {tool}")


def _fillet_flange(sc, crv, surf, spec):
    """Fillet flange: an arc of `radius` leaving the surface tangentially, then a straight flange."""
    r, L, ang, side = spec["radius"], spec["length"], math.radians(spec["angle"]), spec["side"]
    p0 = np.array(sc.curve_eval(crv, crv[1][crv[0]], 1)[0])
    t0 = np.array(sc.curve_eval(crv, crv[1][crv[0]], 1)[1])
    t0 /= np.linalg.norm(t0)
    u, v, _d = sc.surface_closest(surf, tuple(p0))
    _p, nrm = sc.surface_eval(surf, [(u, v)])
    n = np.array(nrm[0])
    out = np.cross(n, t0) * side
    centre = p0 + n * r
    pts = [p0 - n * 0.0]
    a_mid = ang / 2.0
    on_arc = lambda a: centre + (-n * math.cos(a) + out * math.sin(a)) * r
    arc = sc.arc_three_points(tuple(on_arc(0.0)), tuple(on_arc(a_mid)), tuple(on_arc(ang)), 6, 1)
    end = on_arc(ang)
    d = np.array(on_arc(ang + 1e-4)) - end
    d /= np.linalg.norm(d)
    line = sc.curve_from_cvs([tuple(end), tuple(end + d * L)], 1, "chord")
    profile, _g = sc.curve_join(arc, line)
    del pts
    return sc.surface_rail1(profile, crv, 1.0)


def _join_chain(sc, cs):
    """Join a chain of curves into one: (curve, sorted joint parameters in its domain)."""
    acc, joints = cs[0], []
    for c in cs[1:]:
        ends = [np.array(sc.curve_eval(acc, t, 0)[0]) for t in (acc[1][acc[0]], acc[1][-acc[0] - 1])]
        cends = [np.array(sc.curve_eval(c, t, 0)[0]) for t in (c[1][c[0]], c[1][-c[0] - 1])]
        jp = min(((e, f) for e in ends for f in cends), key=lambda ef: np.linalg.norm(ef[0] - ef[1]))[1]
        joints.append(tuple(jp))
        acc, _gap = sc.curve_join(acc, c)
    return acc, sorted(sc.curve_closest(acc, jp)[0] for jp in joints)


def _path_chain(sc, cs):
    """Profile's path: (curve, joint parameters). Each curve keeps its own parameter length in the chain (Alias 2027.1: two one-span
    curves run 0 .. 2, also for Modify range); rational curves are joined by _join_chain."""
    from .blender_nurbs import clamp_curve      # a periodic path (a closed circle): the fits need clamped knots
    cs = [c if c[1][0] == c[1][c[0]] and c[1][-1] == c[1][-c[0] - 1] else clamp_curve(c) for c in cs]
    if len(cs) == 1 or any(c[3] is not None for c in cs):
        return _join_chain(sc, cs)
    deg = max(c[0] for c in cs)
    cs = [c if c[0] == deg else sc.curve_change_degree(c, deg)[0] for c in cs]

    def flat(c):
        return [float(x) - float(c[1][deg]) for x in c[1]], [tuple(map(float, p)) for p in c[2]]

    def turned(kn, P):
        return [kn[-1] - x for x in reversed(kn)], P[::-1]
    kn, P = flat(cs[0])
    joints = []
    for c in cs[1:]:
        kb, B = flat(c)
        gap = lambda p, q: float(np.linalg.norm(np.subtract(p, q)))
        ways = [(gap(P[-1], B[0]), 0, 0), (gap(P[-1], B[-1]), 0, 1), (gap(P[0], B[0]), 1, 0), (gap(P[0], B[-1]), 1, 1)]
        _g, ra, rb = min(ways)
        if ra:
            end = kn[-1]
            kn, P = turned(kn, P)
            joints = [end - j for j in reversed(joints)]
        if rb:
            kb, B = turned(kb, B)
        end = kn[-1]
        joints.append(end)
        P = P[:-1] + [tuple(0.5 * (a + b) for a, b in zip(P[-1], B[0]))] + B[1:]
        kn = kn[:-1] + [end + x for x in kb[deg + 1:]]
    return (deg, kn, P, None), joints


def _cut_pieces(sc, S, spec, pj, qj):
    """Profile's piece [i, j] of the whole surface S (U the profile, V the path), V the profile as Alias: cut at the joints of the
    profile's and the path's chains, with Bezier Surfaces at every knot."""
    i, j = spec.get("piece", (0, 0))
    if spec.get("single"):
        qj = []
    if spec.get("bezier"):
        inner = lambda kn, d: sorted({round(float(x), 12) for x in kn if kn[d] + 1e-9 < x < kn[-d - 1] - 1e-9})
        pj, qj = inner(S[2], S[0]), inner(S[3], S[1])
    if spec.get("count"):
        return len(pj) + 1, len(qj) + 1
    if i > len(pj) or j > len(qj):
        raise ValueError("this piece is no longer there (the path or the profile has fewer pieces)")
    return _transposed(_piece_of(sc, _piece_of(sc, S, "u", pj, i), "v", qj, j))


def _piece_of(sc, S, direction, joints, k):
    """Piece k of surface S split at the joint parameters (normalized domain) in u or v."""
    ks = S[2] if direction == "u" else S[3]
    d = S[0] if direction == "u" else S[1]
    a, b = ks[d], ks[-d - 1]
    cuts = [0.0] + [(t - a) / (b - a) for t in joints] + [1.0]
    lo, hi = cuts[k], cuts[k + 1]
    if hi < 1.0 - 1e-9:
        S = sc.surface_split(S, direction, hi)[0]
    if lo > 1e-9:
        S = sc.surface_split(S, direction, lo / hi)[1]
    if lo > 1e-9 or hi < 1.0 - 1e-9:            # its own part of the whole parameter range (Alias)
        kn = S[2] if direction == "u" else S[3]
        k0, k1 = kn[d], kn[-d - 1]
        kn = [a + (b - a) * (lo + (hi - lo) * (x - k0) / (k1 - k0)) for x in kn]
        S = (*S[:2], kn, *S[3:]) if direction == "u" else (*S[:3], kn, *S[4:])
    return S


def _transition_values(tk, V, t, kind):
    """Values V (m x ...) given at the parameters tk (increasing) interpolated at t, as Alias' Transition type
    (alias_check/PROFILE_2027.md, 2026-12-16; 5 and 8 profile sets on paths of 3 and 10 spans):
    GLOBAL the one polynomial through all profiles (exact); LOCAL the quadratic spline through them with its knots half
    way between the inner ones (exact); LINEAR straight between neighbours (exact); LIMITED a cubic per gap with no slope
    at the ends and at the profiles where the shape turns back, curvature continuous at the others (Alias also holds some
    other profiles at no slope; which ones is not known). Held past the ends."""
    tk = np.asarray(tk, dtype=np.float64)
    V = np.asarray(V, dtype=np.float64)
    m = len(tk)
    if t <= tk[0]:
        return V[0]
    if t >= tk[-1]:
        return V[-1]
    i = min(max(int(np.searchsorted(tk, t) - 1), 0), m - 2)
    h = np.diff(tk)
    s = (t - tk[i]) / h[i]
    if kind == "LINEAR" or (m == 2 and kind != "LIMITED"):
        return V[i] * (1 - s) + V[i + 1] * s
    if kind == "GLOBAL":
        return sum(V[a] * np.prod([(t - tk[b]) / (tk[a] - tk[b]) for b in range(m) if b != a]) for a in range(m))
    if kind == "LOCAL":
        from .fflange import _basis
        kn = [tk[0]] * 3 + [(tk[a] + tk[a + 1]) / 2 for a in range(1, m - 2)] + [tk[-1]] * 3
        w = np.linalg.solve(_basis(kn, 2, list(tk)).T, _basis(kn, 2, [t])[0])
        return np.tensordot(w, V, axes=1)
    d = np.array([(V[a + 1] - V[a]) / h[a] for a in range(m - 1)])                     # LIMITED
    A_, rhs = np.eye(m), np.zeros_like(V)
    for a in range(1, m - 1):
        if float(np.sum(d[a - 1] * d[a])) > 0.0:
            A_[a, a - 1:a + 2] = 1 / h[a - 1], 2 / h[a - 1] + 2 / h[a], 1 / h[a]
            rhs[a] = 3 * d[a - 1] / h[a - 1] + 3 * d[a] / h[a]
    D = np.linalg.solve(A_, rhs.reshape(m, -1)).reshape(V.shape)
    h00, h10, h01, h11 = 2 * s ** 3 - 3 * s ** 2 + 1, s ** 3 - 2 * s ** 2 + s, -2 * s ** 3 + 3 * s ** 2, s ** 3 - s ** 2
    return h00 * V[i] + h10 * h[i] * D[i] + h01 * V[i + 1] + h11 * h[i] * D[i + 1]


def _compatible_profiles(sc, profs):
    """The profiles with one degree and knot vector (Alias: profiles of similar segmentation): unchanged when they
    already match, else each refitted with the most spans among them (degree the highest)."""
    same = all(p[0] == profs[0][0] and len(p[1]) == len(profs[0][1]) and
               np.allclose(np.array(p[1]) - p[1][0], np.array(profs[0][1]) - profs[0][1][0]) for p in profs)
    if same and all(p[3] is None for p in profs):
        return [(p[0], list(profs[0][1]), [tuple(map(float, q)) for q in p[2]], None) for p in profs]
    deg = max(p[0] for p in profs)
    spans = max(len(set(p[1][p[0]:len(p[1]) - p[0]])) - 1 for p in profs)
    out = []
    for p in profs:
        k = p[1]
        ts = np.linspace(k[p[0]], k[-p[0] - 1], 12 * spans + 1)
        pts = [tuple(map(float, sc.curve_eval(p, float(t), 0)[0])) for t in ts]
        out.append(sc.curve_fit(pts, deg, spans))
    return out


def _sets_at_ends(sc, path, tk):
    """The profile sets' parameters tk (increasing) with the outer ones put at the path's start / end when they stand within 0.1 mm (a length) of it.
    Alias 2027.1 (alias_check/PROFILE_2027.md, 2026-12-17, 21 cases, start and end, straight and curved paths). The path stays whole: the set keeps its
    place in the path's frame at the end (so it lies up to 0.1 mm off it there), and this offset fades out along the path like the profile's
    shape does: the surface ends at the set and its edge lies a little off the path, as Alias' (CVs within 0.000001 mm)."""
    from . import mm_per_unit
    mm = mm_per_unit(bpy.context.scene)
    lo, hi = float(path[1][path[0]]), float(path[1][-path[0] - 1])
    tk = [float(t) for t in tk]
    for i, e in ((0, lo), (-1, hi)):
        off = float(np.linalg.norm(np.subtract(sc.curve_eval(path, tk[i], 0)[0], sc.curve_eval(path, e, 0)[0]))) * mm
        if off <= 0.1 and abs(tk[i] - e) < 0.5 * (hi - lo):      # (on a closed path the other end is as near)
            tk[i] = e
    return tk


def _profile_transition(sc, profs, path, kind="LOCAL", frame="RADIAL", rebuild=None):
    """Profile with several profile sets (Alias: each set Accepted, then the rail): every profile starts at its end
    nearer to the rail and sits where the rail crosses its plane (_profile_anchor; 2027.1, 2026-12-17); it is held in the rail's frame there (Frame Travel Radial: the rotation-minimizing
    frame; Parallel: fixed axes) and its CVs are interpolated between the profiles along the rail with the
    Transition type; the surface is skinned through the sections (U the profile, V the path, as surface_rail1)."""
    d, k = path[0], path[1]
    lo, hi = float(k[d]), float(k[-d - 1])
    ends = [[float(np.linalg.norm(np.subtract(sc.curve_closest(path, tuple(q))[1], q))) for q in (P[2][0], P[2][-1])] for P in profs]
    size = float(np.ptp(np.array(path[2], float), axis=0).max())
    profs = [_reversed_curve(P) if b < a - 1e-6 * size else P for P, (a, b) in zip(profs, ends)]   # each starts at its end nearer to the path
    tk = [_profile_anchor(sc, P, path) for P in profs]
    order = np.argsort(tk)
    profs = [profs[i] for i in order]
    tk = [tk[i] for i in order]
    profs = _compatible_profiles(sc, profs)
    tk = _sets_at_ends(sc, path, tk)
    if tk[0] > lo + 1e-9 * (hi - lo):           # the path's ends take the outer profiles, as profiles of their own (Alias 2027.1)
        profs, tk = [profs[0]] + profs, [lo] + tk
    if tk[-1] < hi - 1e-9 * (hi - lo):
        profs, tk = profs + [profs[-1]], tk + [hi]

    def held(L):                                # a copy stands in the path's frame as the profile does at its own place
        n = len(L) - 1
        return [L[1] if i == 0 and n and profs[0] is profs[1] else L[n - 1] if i == n and n and profs[n] is profs[n - 1] else v
                for i, v in enumerate(L)]
    if path[3] is None and d >= 3 and len(set(np.round(tk, 9))) == len(tk):
        # Alias 2027.1 (alias_check/PROFILE_2027.md, 2026-12-15 / 16): each CV is interpolated between the profiles in
        # the path's frame there by the Transition type, and the sections are fitted on the path's knots as Profile's
        st_ = list(np.linspace(lo, hi, d + 3)) + [sum(k[i + 1:i + d + 1]) / d for i in range(len(path[2]))]
        grid = sorted(set(np.round(np.linspace(lo, hi, 801), 12)) | set(np.round(tk, 12)) | set(np.round(st_, 12)))
        Xg, _Tg, Fg = _path_frames(sc, path, grid)
        at = {t: i for i, t in enumerate(grid)}
        if frame == "PARALLEL":
            Fg = [Fg[0]] * len(grid)
        Ls = []
        for P, t in zip(profs, tk):
            i = at[round(float(t), 12)]
            Ls.append((np.array(P[2], dtype=np.float64) - Xg[i]) @ Fg[i])
        Ls = held(Ls)

        chain = any(a == b and lo < a < hi for a, b in zip(k, k[d - 1:]))
        if rebuild is not None or chain:        # stations anywhere (also beside a chain's joints): the frames from natural_frames
            nat = natural_frames(sc, path, frame)
            Ln = held([(np.array(P[2], dtype=np.float64) - nat(t)[0]) @ nat(t)[2] for P, t in zip(profs, tk)])

            def free(t):
                x, _tg, f = nat(float(t))
                return x + _transition_values(tk, Ln, float(t), kind) @ f.T
            return _transposed(_alias_section_fit(path, profs[0], free, rebuild))

        def section(t):
            i = at[round(float(t), 12)]
            return Xg[i] + _transition_values(tk, Ls, float(t), kind) @ Fg[i].T
        return _transposed(_alias_section_fit(path, profs[0], section))   # U the profile, as below
    ts = sorted({t for t in np.linspace(lo, hi, max(17, 8 * len(profs) + 1)) if min(abs(t - x) for x in tk) > 1e-9 * (hi - lo)} | set(tk))
    X, _Tg, Fr = _path_frames(sc, path, ts)
    if frame == "PARALLEL":
        Fr = [Fr[0]] * len(ts)
    at = {t: i for i, t in enumerate(ts)}
    L = []
    for P, t in zip(profs, tk):
        i = at[t]
        L.append((np.array(P[2], dtype=np.float64) - X[i]) @ Fr[i])          # local coordinates
    L = held(L)
    sections = []
    for i, t in enumerate(ts):
        Li = _transition_values(tk, L, t, kind)
        W = X[i] + Li @ Fr[i].T
        sections.append((profs[0][0], list(profs[0][1]), [tuple(map(float, q)) for q in W], None))
    S = sc.surface_skin(sections)
    if S[4] == len(sections):                   # skin: U across the sections -> U the profile, V the path
        S = _transposed(S)
    return S


def _profile_piece(sc, curves, spec, surfs=None, touch=None):
    """Alias Profile: the profile set swept along the path chain (Natural orientation: the
    profile rides on the path's rotation-minimizing frame), one surface per profile curve and
    path curve (Alias: Multiple surfaces)."""
    n = spec.get("profiles", 1)
    rebuild = float(spec["rebuild"]) if spec.get("rebuild") else "SINGLE" if spec.get("single") else None      # Rebuild: its tolerance
    if spec.get("sets", 1) > 1:                 # several profile sets along the rail (Transition type)
        m = spec["sets"]
        path, _qj = _path_chain(sc, curves[m:])
        return _cut_pieces(sc, _profile_transition(sc, list(curves[:m]), path, spec.get("transition", "GLOBAL"),
                                                   spec.get("frame", "RADIAL"), rebuild), spec, [], [])
    prof, pj = _join_chain(sc, curves[:n])
    if spec.get("orientation") == "SLIDE" and surfs:   # the sliding surface, then the target (curve or surface)
        on_curve = spec.get("target_kind", "CURVE") == "CURVE"
        path, qj = _path_chain(sc, curves[n:-1] if on_curve else curves[n:])
        S = _profile_slide(sc, prof, path, surfs[0], target_crv=curves[-1] if on_curve else None,
                           target_srf=None if on_curve else surfs[1], profile_point=spec.get("profile_point"),
                           rebuild=rebuild, touch=touch)
        return _cut_pieces(sc, S, spec, pj, qj)
    if spec.get("orientation") in ("GUIDE", "RAIL2", "TARGET"):   # the last picked curve: guide / 2nd rail / target
        on_srf = spec["orientation"] == "TARGET" and spec.get("target_kind") == "SURFACE"
        path, qj = _path_chain(sc, curves[n:] if on_srf else curves[n:-1])
        if on_srf:                              # Rotate to Target, a surface target
            prof = _profile_on_path_start(sc, prof, path, "RADIAL")
            S = _profile_rotate_to_surface(sc, prof, path, surfs[0], spec.get("profile_point"), rebuild, touch)
            return _cut_pieces(sc, S, spec, pj, qj)
        if spec["orientation"] == "RAIL2":      # Alias 2027.1 (2026-12-15 / 17): the profile carried between the two rails
            S = _profile_rail2(sc, prof, path, curves[-1])
            if S is None:                       # it does not stand from rail to rail: as Rail Surface's 2 rails (U the profile)
                S = sc.surface_rail2([prof], path, curves[-1])
            else:
                ta, tb = float(path[1][path[0]]), float(path[1][-path[0] - 1])
                qj = [(q - ta) / (tb - ta) for q in qj]
            return _cut_pieces(sc, S, spec, pj, qj)
        prof = _profile_on_path_start(sc, prof, path, "RADIAL")
        S = _profile_surface_normal(sc, prof, path, None, spec.get("tol", 1e-5), guide=curves[-1],
                                    rail2=spec["orientation"] == "RAIL2", scaling=spec.get("scaling", "NONE"),
                                    target=spec["orientation"] == "TARGET", profile_point=spec.get("profile_point"),
                                    rebuild=rebuild)
        return _cut_pieces(sc, S, spec, pj, qj)
    path, qj = _path_chain(sc, curves[n:])
    if spec.get("range") and not spec.get("range_cut"):      # built before v0.431.0: one surface over the range, along the chain's length
        path, qj = _join_chain(sc, curves[n:])[0], []
    if spec.get("orientation") == "SURFACE_NORMAL" and surfs:
        prof = _profile_on_path_start(sc, prof, path, "RADIAL")
        S = _profile_surface_normal(sc, prof, path, surfs[0], spec.get("tol", 1e-5), rebuild=rebuild)
        return _cut_pieces(sc, S, spec, pj, qj)
    if spec.get("rule") == "ALIAS2027B":        # v0.222.0: the profile placed where the path crosses its plane
        prof = _profile_on_path_start(sc, prof, path, spec.get("frame", "RADIAL"))
        rng = spec.get("range")
        manips = None if plain_manips(spec.get("manips")) else spec["manips"]
        if manips or rebuild is not None:       # v0.419.0: the in-canvas manipulators, Rebuild
            if prof[3] is not None or path[3] is not None:
                raise ValueError("the manipulators and Rebuild do not take rational curves")
            full = natural_section(sc, path, spec.get("frame", "RADIAL"), manips, spec.get("transition", "GLOBAL"),
                                   prof)
            fitted = path
            if rng and (float(rng[0]) > 1e-9 or float(rng[1]) < 1.0 - 1e-9):
                fitted = _profile_range(sc, prof, path, float(rng[0]), float(rng[1]), spec.get("frame", "RADIAL"))[1]
                qj = _inside(fitted, qj)
            ex = spec.get("explicit")
            if ex:
                S = _profile_explicit(sc, prof, fitted, int(ex["u_degree"]), int(ex["v_degree"]),
                                      int(ex["max_spans"]), float(ex["tol"]), full)
            else:
                if fitted[0] < 3:               # the manipulators' change needs a cubic rail
                    fitted = sc.curve_change_degree(fitted, 3)[0]
                Q = np.array(prof[2], float)
                S = _transposed(_alias_section_fit(fitted, prof, lambda t: full(t, Q), rebuild))
            return _cut_pieces(sc, S, spec, pj, qj)
        if rng and (float(rng[0]) > 1e-9 or float(rng[1]) < 1.0 - 1e-9):
            prof, path = _profile_range(sc, prof, path, float(rng[0]), float(rng[1]), spec.get("frame", "RADIAL"))
            qj = _inside(path, qj)
        if spec.get("frame") == "PARALLEL" and prof[3] is None and path[3] is None:
            S = _profile_parallel(sc, prof, path)
            return _cut_pieces(sc, S, spec, pj, qj)
    ex = spec.get("explicit")
    if ex and spec.get("rule") == "ALIAS2027B" and prof[3] is None and path[3] is None:
        S = _profile_explicit(sc, prof, path, int(ex["u_degree"]), int(ex["v_degree"]), int(ex["max_spans"]),
                              float(ex["tol"]))
        return _cut_pieces(sc, S, spec, pj, qj)
    alias = spec.get("rule") in ("ALIAS2027", "ALIAS2027B")   # v0.211.0 (alias_check/PROFILE_2027.md); older builds unchanged
    if alias and prof[3] is None and path[3] is None:
        full, Q = natural_section(sc, path), np.array(prof[2], float)
        S = _transposed(_alias_section_fit(path, prof, lambda t: full(t, Q)))
        return _cut_pieces(sc, S, spec, pj, qj)
    S = sc.surface_rail1(prof, path, 1.0)
    if alias:                                   # Alias: U along the path
        return _cut_pieces(sc, S, spec, pj, qj)
    i, j = spec.get("piece", (0, 0))
    return _piece_of(sc, _piece_of(sc, S, "u", pj, i), "v", qj, j)


def _path_plane(sc, path):
    """The normal of the plane Profile's Radial frame stays upright on: the best-fit plane of 30 points spaced evenly
    along the path's length (measured in Alias 2027.1 to 0.0002 degree, alias_check/PROFILE_2027.md). None when the
    path is flat or straight (the rotation-minimizing frame is the same there)."""
    key = repr(path)
    if key not in _planes:
        a, b = float(path[1][path[0]]), float(path[1][-path[0] - 1])
        ts = np.linspace(a, b, 2001)
        X = np.array([sc.curve_eval(path, float(t), 0)[0] for t in ts], float)
        s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(X, axis=0), axis=1))])
        P = np.array([sc.curve_eval(path, float(t), 0)[0] for t in np.interp(np.linspace(0.0, s[-1], 30), s, ts)], float)
        _u, w, vt = np.linalg.svd(P - P.mean(axis=0), full_matrices=False)
        if len(_planes) > 20:
            _planes.clear()
        _planes[key] = None if w[2] <= 1e-6 * w[0] or w[1] <= 1e-6 * w[0] else vt[2]
    return _planes[key]


_planes = {}


def _upright(up, tg, before=None):
    """The frame (columns tangent, side, tangent x side) with its side square to `up`."""
    r = np.cross(up, tg)
    n = float(np.linalg.norm(r))
    if n < 1e-6:                                # the path runs along the normal there
        r = before[:, 1] - tg * float(before[:, 1] @ tg) if before is not None else np.linalg.svd(tg[None])[2][1]
        n = float(np.linalg.norm(r))
    r = r / n
    return np.column_stack([tg, r, np.cross(tg, r)])


def _path_tangent(sc, path, t, d1=None):
    """The unit tangent of `path` at t (d1: its first derivative there); where the curve stands still (CVs on each other at an end)
    the one right beside."""
    v = np.array(sc.curve_eval(path, float(t), 1)[1] if d1 is None else d1, float)
    n = float(np.linalg.norm(v))
    a, b = float(path[1][path[0]]), float(path[1][-path[0] - 1])
    if n * (b - a) <= 1e-9 * float(np.ptp(np.array(path[2], float), axis=0).max()):
        step = 1e-6 * (b - a)
        v = np.array(sc.curve_eval(path, float(t) - step if t + step > b else float(t) + step, 1)[1], float)
        n = float(np.linalg.norm(v))
        if n < 1e-300:
            raise ValueError("the path has no direction in one place (several CVs on each other)")
    return v / n


def _path_frames(sc, path, ts):
    """Points, unit tangents and frames (columns tangent, r, t x r) of `path` at the parameters `ts` (in order, either
    direction): upright on the path's best-fit plane (_path_plane), on a flat path rotation-minimizing (the same
    turns) by double reflection (Wang et al.) from the first."""
    X, Tg = [], []
    for t in ts:
        d = sc.curve_eval(path, float(t), 1)
        X.append(np.array(d[0], float))
        Tg.append(_path_tangent(sc, path, t, d[1]))
    up = _path_plane(sc, path)
    if up is not None:
        frames = []
        for tg in Tg:
            frames.append(_upright(up, tg, frames[-1] if frames else None))
        return X, Tg, frames
    r = np.cross(Tg[0], (1.0, 0.0, 0.0) if abs(Tg[0][0]) < 0.9 else (0.0, 1.0, 0.0))
    r /= np.linalg.norm(r)
    frames = [np.column_stack([Tg[0], r, np.cross(Tg[0], r)])]
    for k in range(len(ts) - 1):
        v1 = X[k + 1] - X[k]
        c1 = float(v1 @ v1)
        if c1 < 1e-300:
            frames.append(frames[-1])
            continue
        rl = r - (2.0 / c1) * float(v1 @ r) * v1
        tl = Tg[k] - (2.0 / c1) * float(v1 @ Tg[k]) * v1
        v2 = Tg[k + 1] - tl
        c2 = float(v2 @ v2)
        r = rl - (2.0 / c2) * float(v2 @ rl) * v2 if c2 > 1e-300 else rl
        r = r - Tg[k + 1] * float(r @ Tg[k + 1])
        r /= np.linalg.norm(r)
        frames.append(np.column_stack([Tg[k + 1], r, np.cross(Tg[k + 1], r)]))
    return X, Tg, frames


def natural_frames(sc, path, frame="RADIAL"):
    """at(t) -> (point, tangent, frame) of Profile's Natural sweep at any path parameter: _path_frames' frame
    (Parallel: the start frame everywhere)."""
    deg, kn = path[0], path[1]
    ta, tb = float(kn[deg]), float(kn[-deg - 1])
    grid = np.linspace(ta, tb, 1201)
    X, Tg, F = _path_frames(sc, path, grid)
    up = _path_plane(sc, path)

    def at(t):
        i = int(np.clip(round((t - ta) / (tb - ta) * 1200), 0, 1200))
        if abs(grid[i] - t) <= 1e-13 * max(1.0, abs(tb - ta)):
            x, tg, f = X[i], Tg[i], F[i]
        else:
            d = sc.curve_eval(path, float(t), 1)
            x, tg = np.array(d[0], float), _path_tangent(sc, path, t, d[1])
            if up is not None:
                return x, tg, (F[0] if frame == "PARALLEL" else _upright(up, tg, F[i]))
            v1 = x - X[i]                       # one double reflection from the nearest station
            c1 = float(v1 @ v1)
            r = F[i][:, 1]
            if c1 > 1e-300:
                rl = r - (2.0 / c1) * float(v1 @ r) * v1
                v2 = tg - (Tg[i] - (2.0 / c1) * float(v1 @ Tg[i]) * v1)
                c2 = float(v2 @ v2)
                r = rl - (2.0 / c2) * float(v2 @ rl) * v2 if c2 > 1e-300 else rl
            r = r - tg * float(r @ tg)
            r /= np.linalg.norm(r)
            f = np.column_stack([tg, r, np.cross(tg, r)])
        return x, tg, (F[0] if frame == "PARALLEL" else f)
    return at


def manip_axis(P):
    """The scale axis of Profile's manipulators as (cos, sin) in the rail's frame plane: from the profile's start to
    its point farthest away (P: points of the profile in that plane, the first its start; alias_check/PROFILE_2027.md)."""
    P = np.asarray(P, float)
    D = P - P[0]
    n = np.linalg.norm(D, axis=1)
    i = int(np.argmax(n))
    return D[i] / n[i] if n[i] > 1e-12 else np.array([1.0, 0.0])


def manip_stations(path, manips, k):
    """(parameters, 2 x 2 changes of the profile in the rail's frame plane) the sweep is blended between with the
    manipulators [position (share of the path's parameter range), scale along the axis k, scale across it, rotation
    about the rail in degrees]: the rail's ends take the outer ones (as Alias 2027.1, alias_check/PROFILE_2027.md)."""
    deg, kn = path[0], path[1]
    ta, tb = float(kn[deg]), float(kn[-deg - 1])
    tk, Ms = [], []
    for f, s1, s2, ang in sorted((list(map(float, m)) for m in manips), key=lambda m: m[0]):
        t = ta + min(max(f, 0.0), 1.0) * (tb - ta)
        if tk and t - tk[-1] < 1e-9 * (tb - ta):
            continue
        c, s = np.cos(np.radians(ang)), np.sin(np.radians(ang))
        tk.append(t)
        Ms.append(np.array([[c, -s], [s, c]]) @ (s1 * np.outer(k, k) + s2 * (np.eye(2) - np.outer(k, k))))
    if tk[0] - ta > 1e-9 * (tb - ta):
        tk, Ms = [ta] + tk, [Ms[0]] + Ms
    if tb - tk[-1] > 1e-9 * (tb - ta):
        tk, Ms = tk + [tb], Ms + [Ms[-1]]
    return tk, Ms


def natural_section(sc, path, frame="RADIAL", manips=None, kind="GLOBAL", prof=None):
    """section(t, Q): the CVs Q (n x 3, standing at the path's start) carried to the path's parameter t by
    Profile's Natural sweep. With manipulators (prof: the profile curve standing at the path's start) the sweep runs
    through the profile's copies at them, CV by CV, as the Transition type `kind` blends."""
    at = natural_frames(sc, path, frame)
    deg, kn = path[0], path[1]
    X0, _T0, F0 = at(float(kn[deg]))
    tk = None
    if manips:
        us = np.linspace(prof[1][prof[0]], prof[1][-prof[0] - 1], 361)
        P = np.array([sc.curve_eval(prof, float(u), 0)[0] for u in us], float)
        tk, Ms = manip_stations(path, manips, manip_axis(((P - X0) @ F0)[:, 1:]))

    def section(t, Q):
        L = (np.asarray(Q, float) - X0) @ F0
        if tk is not None:
            V = np.array([L[:, 1:] @ m.T for m in Ms])
            L = np.column_stack([L[:, 0], _transition_values(tk, V, float(t), kind)])
        x, _tg, f = at(float(t))
        return x + L @ f.T
    return section


def plain_manips(manips):
    """True when the manipulators change nothing (all at scale 1 and 0 degrees)."""
    return not manips or all(abs(m[1] - 1.0) < 1e-9 and abs(m[2] - 1.0) < 1e-9 and abs(m[3]) < 1e-9 for m in manips)


def _profile_anchor(sc, prof, path):
    """Alias 2027.1's Profile anchor (alias_check/PROFILE_2027.md, 2026-12-09): the path parameter where the path
    crosses the profile's plane (the crossing nearest the profile's start); otherwise the path's point nearest the profile's start."""
    deg, kn = path[0], path[1]
    ta, tb = float(kn[deg]), float(kn[-deg - 1])
    Q = np.array(prof[2], float)
    q0 = Q[0]
    ts = np.linspace(ta, tb, 801)
    X = np.array([sc.curve_eval(path, float(t), 0)[0] for t in ts], float)
    size = max(float(np.ptp(Q, axis=0).max()), float(np.ptp(X, axis=0).max()), 1e-300)
    c = Q.mean(axis=0)
    _u, s, vt = np.linalg.svd(Q - c)
    nrm = vt[-1]
    if len(Q) >= 3 and s[1] > 1e-9 * size and float(np.abs((Q - c) @ nrm).max()) > 1e-9 * size:
        # not planar: the plane nearest to its points at 0, 1/3, 2/3 and 1 of its range (Alias 2027.1, 2026-12-17)
        ka, kb = float(prof[1][prof[0]]), float(prof[1][-prof[0] - 1])
        Q = np.array([sc.curve_eval(prof, ka + (kb - ka) * x / 3.0, 0)[0] for x in range(4)], float)
        c = Q.mean(axis=0)
        nrm = np.linalg.svd(Q - c)[2][-1]
        flat = True
    else:
        flat = float(np.abs((Q - c) @ nrm).max()) <= 1e-9 * size
    roots = []
    if len(Q) >= 3 and flat and s[1] > 1e-9 * size:
        f = (X - c) @ nrm
        for k in range(len(ts)):
            if abs(f[k]) <= 1e-12 * size:
                roots.append(float(ts[k]))
            elif k + 1 < len(ts) and f[k] * f[k + 1] < 0 and abs(f[k + 1]) > 1e-12 * size:
                a, b, fa = float(ts[k]), float(ts[k + 1]), float(f[k])
                for _ in range(80):
                    m = 0.5 * (a + b)
                    fm = float((np.array(sc.curve_eval(path, m, 0)[0], float) - c) @ nrm)
                    if fa * fm <= 0:
                        b = m
                    else:
                        a, fa = m, fm
                roots.append(0.5 * (a + b))
        # a plane through the path's end within 0.0001 mm (the rounding of an object's place) crosses it there
        from . import mm_per_unit
        near = 1e-4 / mm_per_unit(bpy.context.scene)
        roots += [t for t, e, q in ((ta, f[0], f[1]), (tb, f[-1], f[-2])) if abs(e) <= near and abs(q) > abs(e)]
    if roots:
        return min(roots, key=lambda t: float(np.linalg.norm(np.array(sc.curve_eval(path, t, 0)[0], float) - q0)))
    k = int(np.argmin(np.linalg.norm(X - q0, axis=1)))
    a, b = float(ts[max(k - 1, 0)]), float(ts[min(k + 1, len(ts) - 1)])
    dist = lambda t: float(np.linalg.norm(np.array(sc.curve_eval(path, t, 0)[0], float) - q0))
    for _ in range(100):                        # golden section
        m1, m2 = b - 0.618034 * (b - a), a + 0.618034 * (b - a)
        if dist(m1) < dist(m2):
            b = m2
        else:
            a = m1
    return 0.5 * (a + b)


def _plane_hit(sc, crv, X, T, samples=201, beyond=False):
    """The point of `crv` in the plane through X square to T (nearest such crossing), or None. beyond: else the first point of the curve
    continued past its nearer end (its own polynomial, as Alias 2027.1's Guide Curve), up to the curve's whole range."""
    d, k = crv[0], crv[1]
    a, b = float(k[d]), float(k[-d - 1])
    ss = np.linspace(a, b, samples)
    P = np.array([sc.curve_eval(crv, float(s), 0)[0] for s in ss], dtype=np.float64)
    f = (P - X) @ T
    best = None
    for i in range(samples - 1):
        if f[i] * f[i + 1] <= 0:              # a crossing (or the curve's end in the plane)
            if f[i] == 0.0 or f[i + 1] == 0.0:  # a sample in the plane (the bisection would leave it)
                q = P[i] if f[i] == 0.0 else P[i + 1]
            else:
                lo, hi, flo = ss[i], ss[i + 1], f[i]
                for _ in range(40):             # bisection
                    mid = 0.5 * (lo + hi)
                    fm = float((np.array(sc.curve_eval(crv, float(mid), 0)[0]) - X) @ T)
                    if (fm < 0) == (flo < 0):
                        lo, flo = mid, fm
                    else:
                        hi = mid
                q = np.array(sc.curve_eval(crv, float(0.5 * (lo + hi)), 0)[0], dtype=np.float64)
            dd = float(np.linalg.norm(q - X))
            if best is None or dd < best[0]:
                best = (dd, q)
    if best is None and beyond and crv[3] is None:
        for t, way in ((a, -1.0), (b, 1.0)):
            D = [np.array(v, float) / math.factorial(i) for i, v in enumerate(sc.curve_eval(crv, t, d))]
            for x in np.roots([float(v @ T) for v in reversed(D[1:])] + [float((D[0] - X) @ T)]):
                if abs(x.imag) < 1e-9 * (b - a) and 0.0 < x.real * way <= b - a and (best is None or abs(x.real) < best[0]):
                    best = (abs(x.real), sum(v * x.real ** i for i, v in enumerate(D)))
    return None if best is None else best[1]



def _refined_sections(section, deg, kn, pdeg, pk, tol, max_spans=200, one_span=None):
    """Alias' added spans along a sweep (alias_check/PROFILE_2027.md, "How Alias adds the spans"): the sections
    interpolated at the Greville points of the knots kn; where the surface is farthest from the exact sweep one break
    is added, so that a Greville point comes to that place; again until it is within tol or max_spans is reached.
    section(t): the exact sections' CVs (n x 3). one_span(kn): the CVs of the start without inner knots (Alias'
    weighted fit). Returns (knots, CVs: rows along the sweep x n x 3)."""
    from . import offsetrule as rule
    from .fflange import _basis
    kn, pk = [float(x) for x in kn], [float(x) for x in pk]
    ta, tb = kn[deg], kn[-deg - 1]
    cache = {}

    def at(t):
        t = round(float(t), 12)
        if t not in cache:
            cache[t] = np.asarray(section(t), dtype=np.float64)
        return cache[t]

    def slopes(k, d, C):
        """The derivative's knots, degree and CVs."""
        return k[1:-1], d - 1, np.array([d * (C[i + 1] - C[i]) / max(k[i + d + 1] - k[i + 1], 1e-300)
                                         for i in range(len(C) - 1)])
    va, vb = pk[pdeg], pk[-pdeg - 1]
    nv = max(30, 6 * (len(set(pk[pdeg:len(pk) - pdeg])) - 1))
    vs = np.linspace(va, vb, nv + 1)
    W = _basis(pk, pdeg, list(vs))
    vk, vd, Wd = slopes(pk, pdeg, np.eye(len(pk) - pdeg - 1))
    W1 = _basis(vk, vd, list(vs)) @ Wd
    first = sorted(set(kn[deg:len(kn) - deg]))
    grid = max(10, int(np.ceil(30.0 / (len(first) - 1))))           # Alias: 30 even steps on a one-span path
    ts = [a + (b - a) * i / grid for a, b in zip(first[:-1], first[1:]) for i in range(grid + 1)][1:-1]
    ts = sorted(set(round(t, 12) for t in ts))
    gap = 5e-3 * (tb - ta)          # ours: Alias' own breaks come closer at times (0.0007 once)

    while True:
        ncv = len(kn) - deg - 1
        breaks = kn[deg:len(kn) - deg]
        if len(breaks) == 2 and one_span is not None:
            C = one_span(kn)
        else:
            gs = [sum(kn[i + 1:i + deg + 1]) / deg for i in range(ncv)]
            Sx = np.array([at(g) for g in gs])
            C = np.linalg.solve(_basis(kn, deg, gs), Sx.reshape(ncv, -1)).reshape(Sx.shape)
        if len(set(breaks)) - 1 >= max_spans:
            break
        uk, ud, C1 = slopes(kn, deg, C)
        B, B1 = _basis(kn, deg, ts), _basis(uk, ud, ts)
        P = np.einsum('ij,jkl->ikl', B, C)                          # the surface's section CVs at the samples
        Pu = np.einsum('ij,jkl->ikl', B1, C1)
        X = np.array([at(t) for t in ts])
        D = np.einsum('vk,ikl->ivl', W, P - X)
        n = np.cross(np.einsum('vk,ikl->ivl', W, Pu), np.einsum('vk,ikl->ivl', W1, P))
        ln = np.linalg.norm(n, axis=2)
        E = np.where(ln > 1e-12 * max(float(ln.max()), 1e-300),
                     np.abs((D * n).sum(axis=2)) / np.maximum(ln, 1e-300), np.linalg.norm(D, axis=2))

        def foot(t, v):
            """(distance of the sweep's point (t, v) from the surface, the u of the nearest point)"""
            q = _basis(pk, pdeg, [v])[0] @ at(t)
            u, w = t, v
            best = None
            for _ in range(8):
                b, b1 = _basis(pk, pdeg, [w])[0], _basis(vk, vd, [w])[0] @ Wd
                c = np.einsum('j,jkl->kl', _basis(kn, deg, [u])[0], C)
                r = q - b @ c
                e = float(np.linalg.norm(r))
                if best is None or e < best[0]:
                    best = (e, u)
                A = np.column_stack([b @ np.einsum('j,jkl->kl', _basis(uk, ud, [u])[0], C1), b1 @ c])
                du, dw = np.linalg.lstsq(A, r, rcond=None)[0]
                u0, w0 = u, w
                u, w = min(max(u + float(du), ta), tb), min(max(w + float(dw), va), vb)
                if abs(u - u0) < 1e-12 * (tb - ta) and abs(w - w0) < 1e-12 * (vb - va):
                    break
            return best

        def top(f, x, h, lo, hi):
            """The maximum of f next to x, by parabolas."""
            fx = f(x)
            for _ in range(4):
                l, r = max(x - h, lo), min(x + h, hi)
                fl, fr = f(l), f(r)
                y = r if fr > fx else l
                if l < x < r and fx >= max(fl, fr):
                    den = (x - l) * (fx - fr) - (x - r) * (fx - fl)
                    y = x - 0.5 * ((x - l) ** 2 * (fx - fr) - (x - r) ** 2 * (fx - fl)) / den if den else x
                    h *= 0.1
                fy = f(y)
                if fy > fx:
                    x, fx = y, fy
            return x

        G = np.pad(E, 1, constant_values=-1.0)
        peak = np.ones(E.shape, bool)
        for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            peak &= E >= np.roll(np.roll(G, a, 0), b, 1)[1:-1, 1:-1]
        found = [(0 < q < nv, float(E[p, q]), int(p), int(q)) for p, q in np.argwhere(peak & (E >= 0.5 * tol))]
        add = None
        # Alias takes the peaks inside the profile before those on its ends (one part: the rail curved in space)
        for _in, _e, i, jv in sorted(found, key=lambda x: (not x[0], -x[1])):
            t, v = ts[i], float(vs[jv])
            if 0 < jv < nv:                                       # on the profile's end Alias keeps the sample
                h = 0.5 * (ts[1] - ts[0])
                for _ in range(2):
                    t = top(lambda x: foot(x, v)[0], t, h, ta, tb)
                    v = top(lambda x: foot(t, x)[0], v, 0.5 * (vb - va) / nv, va, vb)
                    h *= 0.1
            e, u = foot(t, v)
            if max(e, foot(ts[i], float(vs[jv]))[0]) <= tol:
                continue
            s = rule.keep_clear(breaks, rule.greville_break(breaks, u, deg), gap)
            if s is not None:
                add = s
                break
        if add is None:
            break
        kn = sorted(kn + [add])
    return kn, C


def _rebuild_section_fit(path, prof, section, tol):
    """Profile's Rebuild (alias_check/PROFILE_2027.md): the path's knots with Alias' added breaks, until the surface
    is within tol of the exact sweep."""
    deg, kn = path[0], [float(x) for x in path[1]]
    kn, C = _refined_sections(section, deg, kn, prof[0], prof[1], tol,
                              one_span=lambda k: _one_span_sections(k, deg, section))
    return (deg, prof[0], kn, [float(x) for x in prof[1]], len(C), len(prof[2]),
            [tuple(map(float, q)) for row in C for q in row], None)


def _one_span_sections(kn, deg, section):
    """Alias' one-span fit of sections (alias_check/PROFILE_2027.md): degree + 3 even steps, least squares of all CVs
    with the two end sections weighted 10, then the end rows put on the exact ends."""
    from .fflange import _basis
    from .offsetrule import end_weighted_fit
    ts = [float(t) for t in np.linspace(kn[deg], kn[-deg - 1], deg + 3)]
    Sx = np.array([np.asarray(section(t), dtype=np.float64) for t in ts])
    return end_weighted_fit(np.asarray(_basis(kn, deg, ts), dtype=np.float64),
                            Sx.reshape(len(ts), -1)).reshape(deg + 1, -1, 3)


def _joint_directions(kn, deg, prof, section, C, ends):
    """Alias 2027.1's second step for a one-span piece of a chain (rows C of _one_span_sections, changed in place): at its ends inside
    the chain (`ends`: start, end) the surface leaves the joint in the exact sweep's direction (alias_check/PROFILE_2027.md, "The joint
    again"). It is done at points along the section: its Greville points when the profile has several spans, else degree + 3 even
    steps, the row of CVs beside the joint then fitted through them as the sections along the path are (ends weighted 10). The row
    moves square to the direction there; with one joint the other inner row of a cubic piece moves back by 0.7388 of it (measured),
    with two joints each row follows its own. Within 0.007 mm on eight recorded pieces (moves up to 0.6 mm), 0.015 on one of 2.4 mm."""
    from .fflange import _basis
    from .offsetrule import end_weighted_fit
    m, p = C.shape[1], prof[0]
    if deg < 3 or m < 3:
        return
    a, b = float(kn[deg]), float(kn[-deg - 1])
    kv = [float(x) for x in prof[1]]
    one = m == p + 1
    vs = [float(v) for v in np.linspace(kv[p], kv[-p - 1], p + 3)] if one else [sum(kv[i + 1:i + p + 1]) / p for i in range(m)]
    Bv = np.asarray(_basis(kv, p, vs), dtype=np.float64)
    X = np.einsum("vj,ujk->uvk", Bv, C)
    sides = []
    for t, sign, joint in ((a, 1.0, 0), (b, -1.0, 1)):
        if ends[joint]:
            h = 1e-4 * (b - a)
            S1, S2 = (np.asarray(section(t + sign * h * i), dtype=np.float64) for i in (1, 2))
            sides.append((joint, Bv @ ((4.0 * S1 - 3.0 * C[-joint] - S2) / 2.0)))         # the sweep's direction away from the joint
    if deg == 3:
        M = np.array([[1.0, 0.7388], [0.7388, 1.0]]) if len(sides) == 1 else np.eye(2)
    else:
        Bu = np.asarray(_basis(kn, deg, [float(x) for x in np.linspace(a, b, deg + 4)]), dtype=np.float64)[:, 1:-1]
        M = Bu.T @ Bu
    for i in range(len(vs)):
        rows, rhs = [], []
        for joint, D in sides:
            n = np.linalg.norm(D[i])
            if n < 1e-12:
                continue
            row, at = (1, 0) if joint == 0 else (-2, -1)
            for q in np.linalg.svd((D[i] / n).reshape(1, 3))[2][1:]:                       # the two directions square to it
                r = np.zeros((deg - 1, 3))
                r[row - 1 if joint == 0 else -1] = q
                rows.append(r.ravel())
                rhs.append(-float(q @ (X[row, i] - X[at, i])))
        if rows:
            A = np.array(rows)
            MA = np.linalg.solve(np.kron(M, np.eye(3)), A.T)
            X[1:-1, i] += (MA @ np.linalg.lstsq(A @ MA, np.array(rhs), rcond=1e-10)[0]).reshape(deg - 1, 3)
    Y = X[1:-1].transpose(1, 0, 2).reshape(len(vs), -1)
    Y = end_weighted_fit(Bv, Y) if one else np.linalg.solve(Bv, Y)
    C[1:-1] = np.asarray(Y).reshape(m, deg - 1, 3).transpose(1, 0, 2)


def _alias_section_fit(path, prof, section, rebuild=None, ends=(False, False)):
    """Alias 2027.1's fit of Profile's sections along the path (alias_check/PROFILE_2027.md): the path's degree and
    knots; a one-span path: the sections at degree + 3 even steps of its parameter, least squares with the end
    sections weighted 10 (_one_span_sections; Natural within 1e-6 mm); several spans: interpolation at the path's Greville points. section(t): the profile's CVs (n x 3) at the path's
    parameter t. rebuild: Profile's Rebuild, to this tolerance, or "SINGLE": Surface type Single surface (a chain's joints become single
    knots, the sections interpolated at the Greville points). Returns the surface laid out with U along the path
    (deg, prof deg, ...)."""
    from .fflange import _basis
    deg, kn = path[0], [float(x) for x in path[1]]
    joint = [i for i in range(deg + 1, len(kn) - 2 * deg) if kn[i + deg - 1] == kn[i] > kn[deg] and kn[i] < kn[-1]]
    if rebuild == "SINGLE":
        for i in reversed(joint):
            del kn[i + 1:i + deg]
        path, rebuild, joint = (deg, kn, [None] * (len(kn) - deg - 1), None), None, []
    if joint:                                   # a chain: every curve of the path its own fit
        i = joint[0]
        A, B = (_alias_section_fit(c, prof, section, None, e) for c, e in (       # (Alias: Rebuild changes nothing in a chain)
            ((deg, kn[:i + deg] + [kn[i]], path[2][:i], None), (ends[0], True)),
            ((deg, [kn[i]] + kn[i:], path[2][i - 1:], None), (True, ends[1]))))
        return (*A[:2], A[2][:-1] + B[2][deg + 1:], A[3], A[4] + B[4] - 1, A[5], A[6] + B[6][A[5]:], None)
    if rebuild is not None:
        return _rebuild_section_fit(path, prof, section, rebuild)
    ncv = len(path[2])
    if len(set(kn[deg:len(kn) - deg])) == 2 and ncv == deg + 1:
        C = _one_span_sections(kn, deg, section)
        if any(ends):
            _joint_directions(kn, deg, prof, section, C, ends)
    else:
        ts = [sum(kn[i + 1:i + deg + 1]) / deg for i in range(ncv)]
        Sx = np.array([section(t) for t in ts])     # stations x profile CVs x 3
        C = np.linalg.solve(_basis(kn, deg, ts), Sx.reshape(ncv, -1)).reshape(Sx.shape)
    m = C.shape[1]
    return (deg, prof[0], kn, [float(x) for x in prof[1]], ncv, m,
            [tuple(map(float, q)) for row in C for q in row], None)

def _profile_rotate_to_surface(sc, prof, path, target, profile_point=None, rebuild=None, touch=None):
    """Profile Orientation Rotate to Target with a surface target (alias_check/PROFILE_2027.md: Alias stops within its
    0.01 mm tolerance of the contact, this is exact; Alias builds nothing where only the profile's tip can reach): at every station the profile turns about the path, from its place on the rotation-minimizing frame, until
    it touches the target surface. Every profile point meets the target's section by the plane it turns in after a
    turn of its own; the first one to meet it, with all others still on the same side, decides. The side found at the
    start is kept along the path. A profile standing across the target at the start is turned back out of it the
    short way. profile_point (Use Profile Point): only that point counts. Laid out as surface_rail1's."""
    if prof[3] is not None or path[3] is not None:
        raise ValueError("Rotate to Target: rational curves are not supported")
    if path[0] < 3:
        path = sc.curve_change_degree(path, 3)[0]
    deg, kn = path[0], path[1]
    ta = float(kn[deg])
    at = natural_frames(sc, path)
    X0, _t, F0 = at(ta)
    Lq = (np.array(prof[2], float) - X0) @ F0
    pk = prof[1]
    ua, ub = float(pk[prof[0]]), float(pk[-prof[0] - 1])

    def local(u):
        return (np.array(sc.curve_eval(prof, float(u), 0)[0], float) - X0) @ F0
    us = np.linspace(ua, ub, 61) if profile_point is None else \
        np.array([ua + min(max(float(profile_point), 0.0), 1.0) * (ub - ua)])
    Lp = np.array([local(u) for u in us])
    rho_p = np.hypot(Lp[:, 1], Lp[:, 2])
    size = float(rho_p.max()) or 1.0
    ru = (float(target[2][target[0]]), float(target[2][-target[0] - 1]))
    rv = (float(target[3][target[1]]), float(target[3][-target[1] - 1]))
    lo_uv, hi_uv = np.array([ru[0], rv[0]]), np.array([ru[1], rv[1]])
    N = 81
    gu, gv = np.linspace(*ru, N), np.linspace(*rv, N)
    G = np.array(sc.surface_eval(target, [(float(a), float(b)) for a in gu for b in gv])[0], float).reshape(N, N, 3)

    def segments(X, T):
        """The target's section by the plane through X square to T: (point a, point b, uv a, uv b) per cell."""
        f = (G - X) @ T
        f = np.where(np.abs(f) < 1e-12 * size, 1e-12 * size, f)
        c4 = [f[:-1, :-1], f[1:, :-1], f[:-1, 1:], f[1:, 1:]]
        out = []
        for i, j in np.argwhere((np.minimum.reduce(c4) < 0) & (np.maximum.reduce(c4) > 0)):
            cor = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]
            hits = []
            for a, b in zip(cor, cor[1:] + cor[:1]):
                if f[a] * f[b] < 0:
                    w = f[a] / (f[a] - f[b])
                    hits.append((G[a] + w * (G[b] - G[a]),
                                 np.array([gu[a[0]] + w * (gu[b[0]] - gu[a[0]]), gv[a[1]] + w * (gv[b[1]] - gv[a[1]])])))
            for a, b in zip(hits[0::2], hits[1::2]):
                out.append((a[0], b[0], a[1], b[1]))
        return out

    def on_target(uv, X, T, rho):
        """The target's point in the plane through X square to T and rho from X, by Newton from uv (None: off the surface)."""
        uv = np.clip(np.array(uv, float), lo_uv, hi_uv)
        step = 1e-6 * (hi_uv - lo_uv)
        for _ in range(25):
            qs = [uv, uv.copy(), uv.copy()]
            for k in (0, 1):
                qs[k + 1][k] += step[k] if uv[k] + step[k] <= hi_uv[k] else -step[k]
            P = np.array(sc.surface_eval(target, [(float(q[0]), float(q[1])) for q in qs])[0], float) - X
            R = np.column_stack([P @ T, np.linalg.norm(P, axis=1) - rho])
            if float(np.abs(R[0]).max()) < 1e-10 * size:
                return P[0] + X, uv
            J = np.column_stack([(R[k + 1] - R[0]) / (qs[k + 1][k] - uv[k]) for k in (0, 1)])
            try:
                new = uv - np.linalg.solve(J, R[0])
            except np.linalg.LinAlgError:
                return None
            if np.any(new < lo_uv - 0.02 * (hi_uv - lo_uv)) or np.any(new > hi_uv + 0.02 * (hi_uv - lo_uv)):
                return None
            uv = np.clip(new, lo_uv, hi_uv)
        return None

    def turn(q, L, F, X, near):
        """The turn about the path that brings the local point L onto the direction of q, nearest `near`."""
        g = q - X
        a = float(np.arctan2(g @ F[:, 2], g @ F[:, 1]) - np.arctan2(L[2], L[1]))
        return near + (a - near + np.pi) % (2 * np.pi) - np.pi

    def turn_at(t, near, side):
        X, T, F = at(t)
        planes = {}                             # a profile not square to the path: every point turns in its own plane
        rows = []                               # per profile sample its nearest turn: (turn, sample, uv)
        for j, L in enumerate(Lp):
            rho = float(rho_p[j])
            if rho < 1e-9 * size:
                continue
            best = None
            lift = round(float(L[0]) / size, 9) * size
            O = X + lift * T
            if lift not in planes:
                planes[lift] = segments(O, T)
            for a, b, uva, uvb in planes[lift]:         # where the section is rho from the path
                da, d = a - O, b - a
                qa, qb, qc = float(d @ d), 2 * float(da @ d), float(da @ da) - rho * rho
                disc = qb * qb - 4 * qa * qc
                if qa < 1e-300 or disc < 0:
                    continue
                for sg in (-1.0, 1.0):
                    w = (-qb + sg * np.sqrt(disc)) / (2 * qa)
                    if -1e-9 <= w <= 1 + 1e-9:
                        phi = turn(a + w * d, L, F, O, near)
                        if best is None or abs(phi - near) < abs(best[0] - near):
                            best = (phi, j, uva + w * (uvb - uva))
            if best is not None:
                rows.append(best)
        if not rows:
            raise ValueError("Rotate to Target: the profile does not reach the target surface there")
        lo, hi = min(rows, key=lambda r: r[0]), max(rows, key=lambda r: r[0])
        if side is None:
            across = any(a[0] * b[0] < 0 and b[1] - a[1] == 1 and abs(a[0] - b[0]) < 0.5
                         for a, b in zip(rows[:-1], rows[1:]))
            if across:                          # the profile stands across the target
                side = 1 if abs(lo[0]) <= abs(hi[0]) else -1
            else:                               # clear of it: the nearer contact, whichever way round
                side = 1 if min(rows, key=lambda r: abs(r[0]))[0] >= 0.0 else -1
                rows = [r for r in rows if r[0] * side >= 0.0]
        top = min(rows, key=lambda r: side * r[0])

        def exact(u, uv):
            L = local(u)
            O = X + float(L[0]) * T
            q = on_target(uv, O, T, float(np.hypot(L[1], L[2])))
            return None if q is None else (turn(q[0], L, F, O, top[0]), q[1])
        j = top[1]
        e0 = exact(us[j], top[2])
        if e0 is None:
            return top[0], side
        phi = e0[0]
        if len(us) > 1:                         # the contact between the profile's samples
            a_, b_ = us[max(j - 6, 0)], us[min(j + 6, len(us) - 1)]      # (the samples' own contact is coarse)
            gr = 0.5 * (np.sqrt(5.0) - 1.0)

            def val(u):
                q = exact(u, e0[1])
                return np.inf if q is None else side * q[0]
            c_, d_ = b_ - gr * (b_ - a_), a_ + gr * (b_ - a_)
            fc, fd = val(c_), val(d_)
            for _ in range(50):
                if fc < fd:
                    b_, d_, fd = d_, c_, fc
                    c_ = b_ - gr * (b_ - a_)
                    fc = val(c_)
                else:
                    a_, c_, fc = c_, d_, fd
                    d_ = a_ + gr * (b_ - a_)
                    fd = val(d_)
            phi = side * min(side * phi, fc, fd)
        return phi, side
    done = {}

    def section(t):
        t = float(t)
        if not done:
            done[ta] = turn_at(ta, 0.0, None)
        if t not in done:
            done[t] = turn_at(t, *done[min(done, key=lambda s: abs(s - t))])
        c, s = np.cos(done[t][0]), np.sin(done[t][0])
        X, _T, F = at(t)
        return X + np.column_stack([Lq[:, 0], c * Lq[:, 1] - s * Lq[:, 2], s * Lq[:, 1] + c * Lq[:, 2]]) @ F.T
    if touch is not None:                       # for the Touch line
        touch.update(path=path, prof=prof, section=section)
    return _transposed(_alias_section_fit(path, prof, section, rebuild))


def _profile_slide(sc, prof, path, slide, target_crv=None, target_srf=None, profile_point=None, rebuild=None,
                   touch=None):
    """Alias 2027.1's Profile Orientation Slide to Target (alias_check/PROFILE_2027.md, 2026-12-15): at every
    station of the path the profile is held in the sliding surface's frame (the path's tangent, the surface's
    tangent in the path's normal plane, the surface's normal; as it stands at the path's start, attached at its end
    nearer the surface) and slid along the surface's section in the normal plane until it touches the target: a
    curve where it crosses the normal plane (Alias' CVs within 1e-4 mm on a flat and a curved sliding surface), or a
    surface (the first contact from the previous station's place; not compared in Alias). profile_point: the share
    of the profile's parameter range of the point that must touch (Use Profile Point). The sections are fitted as
    Profile's (one-span path: 6 even sections, least squares with the end sections kept; else interpolation at the
    path's Greville points). Laid out as surface_rail1's (U the profile, V the path)."""
    from .fflange import _basis
    if prof[3] is not None or path[3] is not None:
        raise ValueError("Slide to Target: rational curves are not supported")
    if path[0] < 3:                             # the sections are fitted in the path's degree: at least cubic
        path = sc.curve_change_degree(path, 3)[0]
    deg, kn = path[0], [float(x) for x in path[1]]
    ta, tb = kn[deg], kn[-deg - 1]
    Q = np.array(prof[2], float)
    pk = prof[1]
    us = np.linspace(float(pk[prof[0]]), float(pk[-prof[0] - 1]), 401)
    Pp = np.array([sc.curve_eval(prof, float(u), 0)[0] for u in us], float)
    size = float(np.linalg.norm(Pp.max(axis=0) - Pp.min(axis=0))) or 1.0
    W = np.array(slide[6], float)
    reach = float(np.linalg.norm(W.max(axis=0) - W.min(axis=0)))   # the sliding surface's size: how far to march

    def foot(p):                                # the sliding surface's point nearest p and its unit normal
        u, v, _d = sc.surface_closest(slide, tuple(map(float, p)))
        pts, nr = sc.surface_eval(slide, [(u, v)])
        n = np.array(nr[0], float)
        return np.array(pts[0], float), n / (np.linalg.norm(n) or 1.0)

    def on_section(p, X, T):                    # on the surface and in the plane through X square to T, near p
        q, n = foot(p)
        for _ in range(40):
            off = float((q - X) @ T)
            if abs(off) < 1e-11 * size:
                break
            dT = T - n * float(T @ n)           # the way across the plane within the tangent plane
            dd = float(dT @ T)
            if dd < 1e-9:
                break
            q, n = foot(q - dT * (off / dd))
        return q, n

    # the attachment: the profile's end nearer the sliding surface, the frame there
    X0 = np.array(sc.curve_eval(path, ta, 1)[0], float)
    T0 = _path_tangent(sc, path, ta)
    ends = [foot(Pp[0]), foot(Pp[-1])]
    e = 0 if np.linalg.norm(ends[0][0] - Pp[0]) <= np.linalg.norm(ends[1][0] - Pp[-1]) else 1
    A0, n0 = ends[e]
    sgn = 1.0 if float((Pp.mean(axis=0) - A0) @ n0) >= 0.0 else -1.0     # the normal toward the profile
    n0 = sgn * (n0 - T0 * float(T0 @ n0))
    n0 /= np.linalg.norm(n0)
    F0 = np.column_stack([T0, np.cross(n0, T0), n0])
    Ls = (Pp - A0) @ F0                         # the profile's samples and CVs in the attachment frame
    Lq = (Q - A0) @ F0
    if profile_point is not None:
        Ls = Ls[[int(round(min(max(float(profile_point), 0.0), 1.0) * (len(us) - 1)))]]

    def place(A, n, T, L):
        n = n - T * float(T @ n)
        n = n / (np.linalg.norm(n) or 1.0)
        return A + L @ np.vstack([T, np.cross(n, T), n])

    def seg_dist(P, G):                         # distance from G to the polyline P (one point: to it)
        if len(P) == 1:
            return float(np.linalg.norm(P[0] - G))
        a, b = P[:-1], P[1:]
        ab = b - a
        w = np.clip(np.einsum('ij,ij->i', G - a, ab) / np.maximum(np.einsum('ij,ij->i', ab, ab), 1e-300), 0, 1)
        return float(np.min(np.linalg.norm(a + w[:, None] * ab - G, axis=1)))

    def srf_touch(P):                           # does the profile reach the target surface (touch or cross)?
        step = max(1, len(P) // 100)
        side, near = set(), np.inf
        for p in P[::step]:
            u, v, d = sc.surface_closest(target_srf, tuple(map(float, p)))
            near = min(near, d)
            c, nr = sc.surface_eval(target_srf, [(u, v)])
            side.add(float((p - np.array(c[0], float)) @ np.array(nr[0], float)) > 0.0)
        return len(side) == 2 or near <= 1e-6 * size

    state = {"s": None}

    def section(t):
        d = sc.curve_eval(path, float(t), 1)
        X, T = np.array(d[0], float), np.array(d[1], float)
        T /= np.linalg.norm(T)
        B, nB = on_section(A0 if state["s"] is None else state["A"], X, T)
        if float(nB @ (state["n"] if state["s"] is not None else n0)) < 0.0:
            nB = -nB
        # the section of the sliding surface, marched both ways from B
        h, N = max(size, reach) / 100.0, 220
        nodes = {0: (B, nB)}
        for sgn_ in (1, -1):
            A, n = B, nB
            for k in range(1, N + 1):
                w = np.cross(n, T)
                A2, n2 = on_section(A + sgn_ * h * w, X, T)
                if float(n2 @ n) < 0.0:
                    n2 = -n2
                if np.linalg.norm(A2 - A) < 0.2 * h:                 # the surface ends here
                    break
                A, n = A2, n2
                nodes[sgn_ * k] = (A, n)
        ks = sorted(nodes)
        G = _plane_hit(sc, target_crv, X, T) if target_crv is not None else None
        if target_crv is not None and G is None:
            raise ValueError("Slide to Target: the target curve does not cross the path's normal plane there")

        def gap(A, n):
            P = place(A, n, T, Ls)
            return seg_dist(P, G)

        def at(x):                              # the section point x node steps along (between nodes: projected)
            i0 = int(np.floor(x))
            i0 = min(max(i0, ks[0]), ks[-1] - 1)
            f = x - i0
            A = nodes[i0][0] * (1 - f) + nodes[i0 + 1][0] * f
            A2, n2 = on_section(A, X, T)
            if float(n2 @ nodes[i0][1]) < 0.0:
                n2 = -n2
            return A2, n2

        if G is not None:                       # a curve target: the place nearest the crossing
            g = [gap(*nodes[k]) for k in ks]
            kbest = ks[int(np.argmin(g))]
            lo, hi = max(kbest - 1, ks[0]), min(kbest + 1, ks[-1])
            gr = 0.5 * (np.sqrt(5.0) - 1.0)
            a_, b_ = float(lo), float(hi)
            c_, d_ = b_ - gr * (b_ - a_), a_ + gr * (b_ - a_)
            fc, fd = gap(*at(c_)), gap(*at(d_))
            for _ in range(60):
                if fc < fd:
                    b_, d_, fd = d_, c_, fc
                    c_ = b_ - gr * (b_ - a_)
                    fc = gap(*at(c_))
                else:
                    a_, c_, fc = c_, d_, fd
                    d_ = a_ + gr * (b_ - a_)
                    fd = gap(*at(d_))
            xs = 0.5 * (a_ + b_)
        else:                                   # a surface target: the first contact from the previous place
            hit = {k: srf_touch(place(*nodes[k], T, Ls)) for k in ks}
            bounds = [k for k in ks[:-1] if hit[k] != hit[k + 1]]
            if not bounds:
                raise ValueError("Slide to Target: the profile does not reach the target surface there")
            k0 = min(bounds, key=lambda k: abs(k + 0.5))     # node 0: the previous place carried into this plane
            a_, b_ = float(k0), float(k0 + 1)  # bisection on touching / not touching
            ina = hit[k0]
            for _ in range(40):
                m = 0.5 * (a_ + b_)
                if srf_touch(place(*at(m), T, Ls)) == ina:
                    a_ = m
                else:
                    b_ = m
            xs = b_ if not ina else a_       # the touching side
        A, n = at(xs)
        state.update(s=xs, A=A, n=n)
        return place(A, n, T, Lq)

    if touch is not None:                       # for the Touch line
        touch.update(path=path, prof=prof, section=section)
    return _transposed(_alias_section_fit(path, prof, section, rebuild))


def profile_touch_line(spec):
    """Profile's Touch line type Free Curve (alias_check/PROFILE_2027.md): the curve along which the turned or slid
    profile touches the target surface, through its exact places at the stations the surface's sections are fitted at."""
    from . import sc
    curves = [curve_world(bpy.data.objects[n]) for n in spec["curves"]]
    surfs = [surface_world(n) for n in spec["surfaces"]]
    got = {}
    _profile_piece(sc, curves, {**spec, "piece": (0, 0)}, surfs, got)
    prof, section, target = got["prof"], got["section"], surfs[-1]
    ua, ub = float(prof[1][prof[0]]), float(prof[1][-prof[0] - 1])
    point = spec.get("profile_point")

    def contact(t):
        crv = (prof[0], prof[1], [tuple(map(float, q)) for q in section(t)], None)
        at = lambda u: np.array(sc.curve_eval(crv, float(u), 0)[0], float)
        away = lambda u: float(sc.surface_closest(target, tuple(map(float, at(u))))[2])
        if point is not None:
            u = ua + min(max(float(point), 0.0), 1.0) * (ub - ua)
        else:
            us = np.linspace(ua, ub, 61)
            i = int(np.argmin([away(u) for u in us]))
            a, b = us[max(i - 1, 0)], us[min(i + 1, 60)]
            g = 0.5 * (np.sqrt(5.0) - 1.0)
            for _ in range(30):
                c, d = b - g * (b - a), a + g * (b - a)
                a, b = (a, d) if away(c) < away(d) else (c, b)
            u = min((us[i], 0.5 * (a + b)), key=away)
        v = sc.surface_closest(target, tuple(map(float, at(u))))
        return np.array([sc.surface_eval(target, [(v[0], v[1])])[0][0]], float)
    S = _alias_section_fit(got["path"], (0, [0.0, 1.0], [None], None), contact)
    return (S[0], S[2], S[6], None)


def update_touch_line(ob, spec):
    """History of a Touch line: it follows the Profile's inputs."""
    from .curveedit import replace_curve
    replace_curve(ob, profile_touch_line(spec))


def _profile_surface_normal(sc, prof, path, S, tol, guide=None, rail2=False, scaling="NONE", target=False,
                            profile_point=None, rebuild=None):
    """Profile with Profile Orientation Surface Normal (Alias 2027 help, not compared in Alias): the profile's
    frame follows the normal of the surface S at the path's closest point (tangent, the normal made square to it,
    their cross product), the profile held in that frame as it is at the path's start; on a path of degree 3
    or more the sections are fitted on the path's knots as Alias 2027.1 (_alias_section_fit; Surface Normal, Guide
    Curve, Rotate to Target compared 2026-12-15 within 0.0006 mm), else every CV track is fitted in the path's
    degree (at least 3), spans halved until within 5 x tol. Laid out as surface_rail1's (U the profile,
    V the path).
    guide (S None): Profile Orientation Guide Curve (the direction to the guide curve's closest point) or 2nd Rail
    (rail2: to the second rail's point at the same share of its parameter range) instead of the normal; scaling
    (Alias' Profile Scaling, by the distance to that curve against the start's): "NONE", "NONPROP" (only along
    the direction to the curve), "PROP" (both directions of the profile's plane).
    target (with guide, Alias' Rotate to Target, a curve target): the profile turns about the path (from the
    path's rotation-minimizing frame) until it touches the target where the target crosses the path's normal
    plane: the profile point as far from the path as that crossing (Use Profile Point: the point at that share of
    the profile's parameter range) is turned onto it; Profile Scaling then scales by that distance against the
    point's own. The sections are fitted on the path's knots as Alias 2027.1 (_alias_section_fit; compared
    2026-12-15 within 0.0006 mm)."""
    from .fflange import _basis, _fit_tracks, halving_spans
    if prof[3] is not None:
        raise ValueError("Surface Normal: a rational profile is not supported")
    Q = np.array(prof[2], float)
    deg, kn = path[0], path[1]
    ta, tb = float(kn[deg]), float(kn[-deg - 1])

    if guide is not None:
        gd, gk = guide[0], guide[1]
        ga, gb = float(gk[gd]), float(gk[-gd - 1])
    if target:
        grid = np.linspace(ta, tb, 801)
        _Xg, _Tg, Fg = _path_frames(sc, path, grid)
        X0_ = np.array(sc.curve_eval(path, ta, 0)[0], float)
        pk = prof[1]
        us = np.linspace(pk[prof[0]], pk[-prof[0] - 1], 401)
        Pp = np.array([sc.curve_eval(prof, float(u), 0)[0] for u in us], float) - X0_
        Lp = Pp @ Fg[0]                         # the profile in the start frame (along, r, n)
        if profile_point is not None:
            Lp = Lp[[int(round(min(max(profile_point, 0.0), 1.0) * (len(us) - 1)))]]

    def target_frame(t):
        i = int(round((t - ta) / (tb - ta) * (len(grid) - 1))) if tb > ta else 0
        F = Fg[min(max(i, 0), len(grid) - 1)]
        d = sc.curve_eval(path, t, 1)
        X = np.array(d[0], float)
        T = np.array(d[1], float)
        T /= np.linalg.norm(T)
        r = F[:, 1] - T * float(T @ F[:, 1])
        r /= np.linalg.norm(r)
        n = np.cross(T, r)
        G = _plane_hit(sc, guide, X, T)
        if G is None:
            raise ValueError("Rotate to Target: the target curve does not cross the path's normal plane there")
        g = G - X
        dG = float(np.hypot(g @ r, g @ n))
        rho = np.hypot(Lp[:, 1], Lp[:, 2])
        j = int(np.argmin(np.abs(rho - dG) - 1e-9 * rho))
        Lj, rj = Lp[j], rho[j]
        for jj in (j - 1, j):                   # between the samples: the point exactly dG out
            if 0 <= jj < len(rho) - 1 and (rho[jj] - dG) * (rho[jj + 1] - dG) <= 0 and rho[jj + 1] != rho[jj]:
                w = (dG - rho[jj]) / (rho[jj + 1] - rho[jj])
                Lj = Lp[jj] + w * (Lp[jj + 1] - Lp[jj])
                rj = float(np.hypot(Lj[1], Lj[2]))
                break
        phi = np.arctan2(g @ n, g @ r) - np.arctan2(Lj[2], Lj[1])
        c, s_ = np.cos(phi), np.sin(phi)
        r2, n2 = c * r + s_ * n, -s_ * r + c * n
        return X, np.column_stack([T, r2, n2]), (dG / rj if rj > 1e-12 else 1.0)

    def frame(t):
        if target:
            return target_frame(t)
        d = sc.curve_eval(path, t, 1)
        X = np.array(d[0], float)
        T = np.array(d[1], float)
        T /= np.linalg.norm(T)
        if guide is None:
            cu, cv, _d = sc.surface_closest(S, tuple(map(float, X)))
            nrm = np.array(sc.surface_eval(S, [(cu, cv)])[1][0], float)
        elif rail2:
            g = sc.curve_eval(guide, ga + (gb - ga) * (t - ta) / (tb - ta), 0)[0]
            nrm = np.array(g, float) - X
        else:                                   # Alias 2027.1: the guide's crossing with the normal plane
            G = _plane_hit(sc, guide, X, T, beyond=True)
            nrm = (G if G is not None else np.array(sc.curve_closest(guide, tuple(map(float, X)))[1], float)) - X
        r = nrm - T * float(T @ nrm)
        dist = float(np.linalg.norm(r))
        if dist < 1e-12:
            raise ValueError("Profile: the path runs along the orientation direction (or touches the guide curve)")
        r /= dist
        return X, np.column_stack([T, r, np.cross(T, r)]), dist

    X0, F0, d0 = frame(ta)
    L0 = F0.T @ (Q - X0).T                      # the profile in the start frame
    if target:                                  # Rotate to Target: held in the path's own frame, turned per station
        L0 = Fg[0].T @ (Q - X0).T
    table = {}

    def rows_at(xs):
        for x in xs:
            x = round(float(x), 12)
            if x not in table:
                Xk, Fk, dk = frame(ta + (tb - ta) * x)
                f = dk / d0 if scaling in ("NONPROP", "PROP") else 1.0
                L = L0 * np.array([[1.0], [f], [f if scaling == "PROP" else 1.0]])
                table[x] = (Fk @ L).T + Xk

    if path[3] is None and deg >= 3:            # Alias 2027.1 (2026-12-15): sections fitted on the path's knots

        def section(t):
            x = (t - ta) / (tb - ta) if tb > ta else 0.0
            rows_at([x])
            return table[round(float(x), 12)]
        return _transposed(_alias_section_fit(path, prof, section, rebuild))
    du = max(deg, 3)
    rows_at(np.linspace(0.0, 1.0, 41))

    def fit(inner):
        b = [0.0] + list(inner) + [1.0]
        for b0, b1 in zip(b[:-1], b[1:]):
            rows_at(np.linspace(b0, b1, du + 4))
        ps = sorted(table)
        T = np.array([table[x] for x in ps])
        knots, C = _fit_tracks(np.array(ps), T, inner, du)
        A = _basis(knots, du, ps)
        dev = np.max(np.linalg.norm(np.einsum('ij,jkl->ikl', A, C) - T, axis=2), axis=1)
        idx = np.clip(np.searchsorted(b, ps, side="right") - 1, 0, len(b) - 2)
        return knots, C, [float(dev[idx == i].max()) if np.any(idx == i) else 0.0 for i in range(len(b) - 1)]

    inner, _log = halving_spans(lambda inn: fit(inn)[2], 5.0 * tol, 128)
    knots, C, _e = fit(inner)
    # the domain of the path, so that the path's joints split the pieces where they are
    kn_path = [ta + (tb - ta) * float(k) for k in knots]
    along = (du, prof[0], kn_path, list(prof[1]), len(C), len(Q), [tuple(map(float, q)) for row in C for q in row],
             None)
    return _transposed(along)


def _inside(path, joints):
    """The joint parameters inside the path's range."""
    a, b = float(path[1][path[0]]), float(path[1][-path[0] - 1])
    return [q for q in joints if a + 1e-9 * (b - a) < q < b - 1e-9 * (b - a)]


def _profile_rail2(sc, prof, path, rail):
    """Profile Orientation 2nd Rail as Alias 2027.1 (alias_check/PROFILE_2027.md, 2026-12-17: exact on a path of three spans and a rail of
    one, both curved in space): path and rail get one degree and all knots of both (range 0 .. 1), and the profile is carried between
    their CVs, not between their points. At CV i it stands on the line e from the path's CV to the rail's: its parts along that line
    scaled with the line's length, the parts across keeping their size, turned with the direction T square to e, where T = g (C[i] -
    C[i - 1]) + (1 - g) (C[i + 1] - C[i]) with C the sum of the two CVs and g the CV's Greville parameter. The surface (U the profile), or
    None when the profile does not run from the path's start to the rail's, or an input is rational."""
    if any(c[3] is not None for c in (prof, path, rail)):
        return None
    deg = max(path[0], rail[0], 2)
    A, B = (c if c[0] == deg else sc.curve_change_degree(c, deg)[0] for c in (path, rail))

    def unit(c):
        a, b = float(c[1][deg]), float(c[1][-deg - 1])
        return (deg, [(float(x) - a) / (b - a) for x in c[1]], c[2], None)
    A, B = unit(A), unit(B)
    Q = np.array(prof[2], float)
    size = float(np.linalg.norm(Q[-1] - Q[0]))
    near = lambda p, q: float(np.linalg.norm(np.subtract(p, q))) < 1e-3 * size
    if near(Q[-1], A[2][0]) and not near(Q[0], A[2][0]):
        S = _profile_rail2(sc, _reversed_curve(prof), path, rail)
        return None if S is None else _turned_u(S)
    if near(Q[-1], B[2][-1]) and not near(Q[-1], B[2][0]):
        B = _reversed_curve(B)
    if not near(Q[0], A[2][0]) or not near(Q[-1], B[2][0]):
        return None
    for x in sorted({round(x, 9) for c in (A, B) for x in c[1] if 1e-9 < x < 1 - 1e-9}):
        m = [sum(abs(y - x) < 1e-8 for y in c[1]) for c in (A, B)]
        for _ in range(m[1] - m[0]):
            A = sc.curve_insert_knot(A, x)
        for _ in range(m[0] - m[1]):
            B = sc.curve_insert_knot(B, x)
    kn, PA, PB = list(A[1]), np.array(A[2], float), np.array(B[2], float)
    C, n = PA + PB, len(PA)

    def frame(i):
        e = PB[i] - PA[i]
        size = float(np.linalg.norm(e))
        e = e / max(size, 1e-300)
        g = sum(kn[i + 1:i + deg + 1]) / deg
        T = (g * (C[i] - C[i - 1]) if i else 0.0) + ((1 - g) * (C[i + 1] - C[i]) if i + 1 < n else 0.0)
        T = T - e * float(T @ e)
        if np.linalg.norm(T) < 1e-12 * max(size, 1e-300):
            raise ValueError("2nd Rail: the path runs along the line to the second rail")
        T = T / np.linalg.norm(T)
        return np.column_stack([e, T, np.cross(T, e)]), size
    F, s0 = frame(0)
    L = (Q - PA[0]) @ F
    rows = []
    for i in range(n):
        F, s = frame(i)
        rows.append(PA[i] + (L * (s / s0, 1.0, 1.0)) @ F.T)
    rows = np.array(rows)
    return _transposed((deg, prof[0], kn, [float(x) for x in prof[1]], n, len(Q), [tuple(map(float, q)) for r in rows for q in r], None))


def _turned_u(S):
    """The surface with its U direction the other way round."""
    du, dv, ku, kv, nu, nv, P, w = S
    turn = lambda rows: None if rows is None else [x for i in reversed(range(nu)) for x in rows[i * nv:(i + 1) * nv]]
    return (du, dv, [ku[0] + ku[-1] - x for x in reversed(ku)], kv, nu, nv, turn(P), turn(w))


def _profile_range(sc, prof, path, f0, f1, frame):
    """Alias 2027.1's Profile Modify range (alias_check/PROFILE_2027.md, 2026-12-14): Profile start / end are
    fractions of the path's parameter domain (a 2-span path 0 .. 2, range 0.2 .. 0.7: knots 0.4 .. 1.4); the profile
    is carried to the range's start (Radial: on the rotation-minimizing frame; Parallel: translated) and swept over
    the path's piece, which keeps its spans (not the full sweep clipped: that is 0.48 mm off on a one-span path)."""
    f0, f1 = sorted((min(max(f0, 0.0), 1.0), min(max(f1, 0.0), 1.0)))
    if f1 - f0 < 1e-6:
        f1 = min(1.0, f0 + 1e-6)
    deg, kn = path[0], path[1]
    ta, tb = float(kn[deg]), float(kn[-deg - 1])
    t0 = ta + f0 * (tb - ta)
    if t0 > ta:
        X0 = np.array(sc.curve_eval(path, ta, 0)[0], float)
        if frame == "PARALLEL":
            X1, M = np.array(sc.curve_eval(path, t0, 0)[0], float), np.eye(3)
        else:
            X, _T, F = _path_frames(sc, path, np.linspace(ta, t0, 1201))
            X1, M = X[-1], F[-1] @ F[0].T
        Q = np.array(prof[2], float) - X0
        prof = (prof[0], prof[1], [tuple(map(float, X1 + M @ q)) for q in Q], prof[3])
    if f1 < 1.0:
        path = sc.curve_split(path, f1)[0]
    if f0 > 0.0:
        path = sc.curve_split(path, f0 / f1)[1]
    kn = [float(k) for k in path[1]]            # the piece keeps its part of the path's range (Alias' knots 0.4 .. 1.4)
    path = (path[0], [t0 + (f1 - f0) * (tb - ta) * (k - kn[0]) / (kn[-1] - kn[0]) for k in kn], path[2], path[3])
    return prof, path


def _profile_on_path_start(sc, prof, path, frame):
    """The profile moved to where it would sit at the path's start: Alias attaches it at the anchor
    (`_profile_anchor`) and sweeps the whole path; Radial carries it back on the rotation-minimizing frame,
    Parallel only translates it. A profile through the path's start is unchanged."""
    deg, kn = path[0], path[1]
    ta = float(kn[deg])
    t0 = _profile_anchor(sc, prof, path)
    X0 = np.array(sc.curve_eval(path, ta, 0)[0], float)
    Xa = np.array(sc.curve_eval(path, t0, 0)[0], float)
    if abs(t0 - ta) <= 1e-12 * max(1.0, abs(float(kn[-deg - 1]) - ta)):
        return prof
    Q = np.array(prof[2], float) - Xa
    if frame == "PARALLEL":
        M = np.eye(3)
    else:
        _X, _T, F = _path_frames(sc, path, np.linspace(t0, ta, 1201))
        M = F[-1] @ F[0].T
    pts = [tuple(map(float, X0 + M @ q)) for q in Q]
    return (prof[0], prof[1], pts, prof[3])


def _reversed_curve(c):
    deg, kn, pts, w = c
    return (deg, [kn[-1] + kn[0] - k for k in reversed(kn)], list(reversed(pts)), None if w is None else list(reversed(w)))


def extrude_along_path(sc, prof, path, style, tol):
    """Alias' Extrude (2027 help, not compared in Alias): the profile swept along the path from where it lies,
    starting at the path's end nearest the profile (Extrude Pivot Closest). Flat: the profile translated (exact: CV
    (i, j) = path CV i + profile CV j - path start). Tube: the profile carried on the path's rotation-minimizing
    frame, keeping its angle to the path; every CV track fitted in the path's degree (at least 3), spans halved
    until within 5 x tol. U along the path, V the profile."""
    from .fflange import _fit_tracks, halving_spans
    Q = np.array(prof[2], float)
    deg, kn = path[0], path[1]
    ends = [np.array(sc.curve_eval(path, float(t), 0)[0], float) for t in (kn[deg], kn[-deg - 1])]
    c = 0.5 * (Q.min(axis=0) + Q.max(axis=0))
    if np.linalg.norm(ends[1] - c) < np.linalg.norm(ends[0] - c):
        path = _reversed_curve(path)
        deg, kn = path[0], path[1]
    ta, tb = float(kn[deg]), float(kn[-deg - 1])
    X0 = np.array(sc.curve_eval(path, ta, 0)[0], float)
    if style == "FLAT":
        if path[3] is not None:
            raise ValueError("a rational path: use Tube")
        P = np.array(path[2], float)
        pts = [tuple(map(float, p + q - X0)) for p in P for q in Q]
        return (deg, prof[0], list(kn), list(prof[1]), len(P), len(Q), pts, prof[3] and [
            1.0 * wq for _p in P for wq in prof[3]])
    if prof[3] is not None:
        raise ValueError("a rational profile: use Flat")
    table = {}

    def rows_at(xs):
        new = [x for x in (round(float(v), 12) for v in xs) if x not in table]
        if not new:
            return
        allx = sorted(set(table) | set(new))
        X, _T, F = _path_frames(sc, path, [ta + (tb - ta) * x for x in allx])
        L0 = F[0].T @ (Q - X0).T                  # the profile in the start frame
        for x, Xk, Fk in zip(allx, X, F):
            table[x] = (Fk @ L0).T + Xk

    du = max(deg, 3)
    rows_at(np.linspace(0.0, 1.0, 41))

    def fit(inner):
        b = [0.0] + list(inner) + [1.0]
        for b0, b1 in zip(b[:-1], b[1:]):
            rows_at(np.linspace(b0, b1, du + 4))
        ps = sorted(table)
        T = np.array([table[x] for x in ps])
        knots, C = _fit_tracks(np.array(ps), T, inner, du)
        from .fflange import _basis
        A = _basis(knots, du, ps)
        dev = np.max(np.linalg.norm(np.einsum('ij,jkl->ikl', A, C) - T, axis=2), axis=1)
        idx = np.clip(np.searchsorted(b, ps, side="right") - 1, 0, len(b) - 2)
        return knots, C, [float(dev[idx == i].max()) if np.any(idx == i) else 0.0 for i in range(len(b) - 1)]

    inner, _log = halving_spans(lambda inn: fit(inn)[2], 5.0 * tol, 128)
    knots, C, _e = fit(inner)
    return (du, prof[0], list(knots), list(prof[1]), len(C), len(Q), [tuple(map(float, q)) for row in C for q in row],
            None)


def _profile_parallel(sc, prof, path):
    """Profile with Frame travel Parallel (Alias 2027.1, exact): the profile translated along the path, CV
    (j, i) = profile CV j + path CV i - path start (the profile already moved to the path's start). Layout as
    surface_rail1 (U the profile, V the path)."""
    Q = np.array(prof[2], float)
    P = np.array(path[2], float)
    X0 = np.array(sc.curve_eval(path, float(path[1][path[0]]), 0)[0], float)
    pts = [tuple(map(float, q + p - X0)) for q in Q for p in P]
    return (prof[0], path[0], list(prof[1]), list(path[1]), len(Q), len(P), pts, None)


def _profile_explicit(sc, prof, path, du, dv, max_spans, tol, section=None):
    """Profile with Explicit control as Alias 2027.1 (alias_check/PROFILE_2027.md): the profile in V degree dv
    (a one-span profile raised exactly, or lowered keeping its end tangents: degree 2 puts the middle CV where they
    meet), the exact sections (the profile carried on the path's rotation-minimizing frame) at du + 3 even steps of
    the path's parameter, every CV track fitted by least squares in degree du with the end sections weighted 10 (Alias'
    one-span results within 1e-6 mm for degree 5 and 7). More spans (Max spans > 1): Alias' added breaks
    (_refined_sections). Returns a SurfT laid out as surface_rail1's (U the
    profile, V the path)."""
    from .fflange import degree_change
    pdeg, pk = prof[0], prof[1]
    if prof[3] is None and len(set(pk[pdeg:len(pk) - pdeg])) == 2:
        Q = degree_change(np.array(prof[2], float), dv)
        kv = [float(pk[pdeg])] * (dv + 1) + [float(pk[-pdeg - 1])] * (dv + 1)
    else:
        pc = prof if prof[0] == dv else sc.curve_change_degree(prof, dv)[0]
        Q, kv = np.array(pc[2], float), list(pc[1])
    deg, kn = path[0], path[1]
    ta, tb = float(kn[deg]), float(kn[-deg - 1])
    if section is None:
        nat = natural_frames(sc, path)
        X0, _t, F0 = nat(ta)
        rel = (Q - X0) @ F0

        def exact(p):
            x, _tg, f = nat(ta + float(p) * (tb - ta))
            return x + rel @ f.T
    else:                                       # the sweep changed by the manipulators
        def exact(p):
            return section(ta + float(p) * (tb - ta), Q)
    knots, C = _refined_sections(exact, du, [0.0] * (du + 1) + [1.0] * (du + 1), dv, kv, tol, max(int(max_spans), 1),
                                 one_span=lambda k: _one_span_sections(k, du, exact))
    ku = [ta + k * (tb - ta) for k in knots]
    nu, nv = C.shape[0], C.shape[1]
    pts = [tuple(map(float, C[i][j])) for j in range(nv) for i in range(nu)]
    return (dv, du, list(kv), ku, nv, nu, pts, None)


def _tube_flange(sc, crv, surf, spec):
    """Tube Flange as Alias 2027 builds it (checked side by side, alias_check/TUBE_FLANGE_2027.md):
    the tube leaves the curve tangent to the surface (G1 Circular), heading away from the surface,
    and bends over `sweep` degrees with `radius` toward the normal side; the flange continues
    straight for `length`. Tube and flange are separate surfaces (spec "part": "tube" or
    "flange"), degree 5 along the curve. Old builds without "part" keep the joined profile."""
    if spec.get("rule") == "STATIONS":         # v0.210.0: Alias' sections at stations across the curve
        return _tube_flange_stations(sc, crv, surf, spec)
    r, L, sweep, side = spec["radius"], spec["length"], math.radians(spec["sweep"]), spec["side"]
    part = spec.get("part")
    u0 = crv[1][crv[0]]
    d = sc.curve_eval(crv, u0, 1)
    p0, t0 = np.array(d[0]), np.array(d[1])
    t0 /= np.linalg.norm(t0)
    u, v, _d = sc.surface_closest(surf, tuple(p0))
    _p, nrm = sc.surface_eval(surf, [(u, v)])
    n = np.array(nrm[0]) * side
    out = np.cross(n, t0)
    out /= np.linalg.norm(out)
    # away from the surface: the middle of its domain must lie on the other side
    du, dv, ku, kv = surf[0], surf[1], surf[2], surf[3]
    mid = np.array(sc.surface_eval(surf, [((ku[du] + ku[-du - 1]) / 2, (kv[dv] + kv[-dv - 1]) / 2)])[0][0])
    if np.dot(mid - p0, out) > 0:
        out = -out
    centre = p0 + n * r
    on_arc = lambda a: centre + (-n * math.cos(a) + out * math.sin(a)) * r
    tube = sc.arc_three_points(tuple(on_arc(0.0)), tuple(on_arc(sweep / 2)), tuple(on_arc(sweep)), 5, 1)
    end = on_arc(sweep)
    tan = n * math.sin(sweep) + out * math.cos(sweep)
    line = sc.curve_from_cvs([tuple(end), tuple(end + tan * L)], 1, "chord") if L > 0 else None
    if part == "flange":
        if line is None:
            raise ValueError("flange length is 0")
        profile = line
    elif part == "tube" or line is None:
        profile = tube
    else:
        profile, _g = sc.curve_join(tube, line)
    rail = crv if crv[0] >= 5 else sc.curve_change_degree(crv, 5)[0]
    s = sc.surface_rail1(profile, rail, 1.0)
    return _transposed(s) if part == "flange" else s    # Alias: the flange's U runs along the curve


def _tube_side(sc, crv, surf):
    """+1: the tube goes along n x t (Alias on a curve on surface, 2027.1); on a surface edge -1 when n x t points
    into the surface (Alias 2027.0.1 built the tube outward from an edge)."""
    return _edge_side(sc, crv, surf) or 1.0


def _edge_side(sc, crv, surf):
    """_tube_side of a curve on a surface edge, None for any other."""
    du, dv, ku, kv = surf[0], surf[1], surf[2], surf[3]
    u0, u1, v0, v1 = ku[du], ku[-du - 1], kv[dv], kv[-dv - 1]
    tm = 0.5 * (crv[1][crv[0]] + crv[1][-crv[0] - 1])
    d = sc.curve_eval(crv, tm, 1)
    p0, t0 = np.array(d[0]), np.array(d[1])
    u, v, _d = sc.surface_closest(surf, tuple(p0))
    tol = 1e-6
    if not (min(u - u0, u1 - u) < tol * (u1 - u0) or min(v - v0, v1 - v) < tol * (v1 - v0)):
        return None
    n = np.array(sc.surface_eval(surf, [(u, v)])[1][0])
    mid = np.array(sc.surface_eval(surf, [((u0 + u1) / 2, (v0 + v1) / 2)])[0][0])
    return -1.0 if float(np.dot(mid - p0, np.cross(n, t0))) > 0.0 else 1.0


def _run_tube_side(sc, spec):
    """_tube_side of a chain (chainrun.py) in the run's direction: what its curves on surface edges say, else n x t."""
    w = 0.0
    for n, j, (rev, turned) in zip(spec["curves"], spec["run"]["of"], spec["run"]["flags"]):
        c = curve_world(bpy.data.objects[n])
        P = np.array([sc.curve_eval(c, float(t), 0)[0] for t in np.linspace(c[1][c[0]], c[1][-c[0] - 1], 33)])
        w += (_edge_side(sc, c, surface_world(spec["surfaces"][j])) or 0.0) * (1.0 if rev == turned else -1.0) \
            * float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum())
    return 1.0 if w >= 0.0 else -1.0


def _longest(spec):
    """A Tube Flange's longest flange (Variable: Flange Length)."""
    return max(spec["length"], spec["end_value"]) if spec.get("variable") == "LENGTH" else spec["length"]


def _tube_flange_stations(sc, crv, surf, spec):
    """Tube Flange from Alias' sections at stations along the curve (fflange.tube_flange); spec "part" tube /
    flange, "side" from _tube_side, "flip" Alias' Tube Flip (the arc turns against the normal)."""
    from .fflange import _tol, tube_flange
    extra = {k: spec[k] for k in ("flange_type", "parting_angle", "pull_vector", "pull_dir", "range", "range_start",
                                  "range_end", "variable", "end_value", "tip", "continuity", "center_radius", "form", "ball")
             if k in spec}
    r = tube_flange(sc, surf, crv, spec["radius"], spec["sweep"], spec["length"], _longest(spec) > 0,
                    spec.get("flip", False), spec.get("side", 1.0), _tol(), spec.get("explicit"), extra)
    S = r["fillet"] if spec.get("part") == "tube" else r["flange"]
    if S is None:
        raise ValueError("flange length is 0")
    return S


def clip_along_u(sc, S, f0, f1):
    """S cut to the fractions f0 .. f1 of its length along U, measured on its V-start edge (Alias' Modify range of
    the fillet tools: Start / End as fractions of the fillet's length)."""
    if f0 <= 0.0 and f1 >= 1.0:
        return S
    if f1 - f0 <= 1e-9:
        raise ValueError("the range is empty")
    def at(S, f):
        """surface_split's (normalized) U at the fraction f of S's length (its V-start edge)."""
        u0, u1, v0 = S[2][0], S[2][-1], S[3][0]
        us = np.linspace(u0, u1, 401)
        P = np.array(sc.surface_eval(S, [(float(u), v0) for u in us])[0])
        sl = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
        return (float(np.interp(f * sl[-1], sl, us)) - u0) / (u1 - u0)
    if f1 < 1.0:
        S = sc.surface_split(S, "U", at(S, f1))[0]      # the pieces are parameterized anew: measure again
    if f0 > 0.0:
        S = sc.surface_split(S, "U", at(S, f0 / f1))[1]
    return S


def _transposed(s):
    """SurfT with U and V swapped (CVs are stored row by row, U outer)."""
    du, dv, ku, kv, nu, nv, pts, w = s
    idx = [i * nv + j for j in range(nv) for i in range(nu)]
    return (dv, du, kv, ku, nv, nu, [pts[k] for k in idx], None if w is None else [w[k] for k in idx])


def _unit_ring(sc, deg, spans):
    """Alias' periodic circle (radius 1, about Z) as exact clamped (degree, knots, [(x, y)])."""
    circ = sc.circle_periodic((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0), deg, spans)
    s = sc.surface_extrude(circ, (0.0, 0.0, 1.0))     # the extrusion stores the circle clamped, exactly
    du, dv, ku, kv, nu, nv, pts = s[:7]
    if nv == 2:
        return du, list(ku), [(pts[i * nv][0], pts[i * nv][1]) for i in range(nu)]
    return dv, list(kv), [(pts[j][0], pts[j][1]) for j in range(nv)]


def _arc_ring(sc, deg, spans, sweep):
    """A ring about Z from angle 0 over `sweep` degrees: Alias' periodic circle at 360, else a non-rational arc of
    the degree and spans fitted to the arc (smooth across its knots; not compared in Alias), as (degree, knots,
    [(x, y)])."""
    if sweep >= 360.0 - 1e-9:
        return _unit_ring(sc, deg, spans)
    a = math.radians(sweep)
    arc = sc.curve_fit([(math.cos(t), math.sin(t), 0.0) for t in np.linspace(0.0, a, 40 * spans + 1)], deg, spans)
    return arc[0], list(arc[1]), [(p[0], p[1]) for p in arc[2]]


def _around_z(prof, ring, centre, flip=False, u_around=True, deg=3):
    """Surface of revolution about Z through `centre`: profile CVs (x = radius, z = height) times the ring.
    As in Alias, U runs around the axis and V along the profile; a straight profile is raised to the primitive's
    degree (Alias' default 3)."""
    pd, pk, pp, _w = prof
    if pd == 1 and len(pp) == 2 and deg > 1:    # Alias primitives have the degree along the height too (exact)
        a, b = np.array(pp[0], dtype=float), np.array(pp[1], dtype=float)
        pp = [tuple(a + (b - a) * t) for t in np.linspace(0.0, 1.0, deg + 1)]
        pd, pk = deg, [0.0] * (deg + 1) + [1.0] * (deg + 1)
    if flip:                                # normals outward, as in Alias
        pp = list(reversed(pp))
        pk = [pk[-1] + pk[0] - k for k in reversed(pk)]
    rd, rk, rp = ring
    if not u_around:                        # U along the profile, V around (Alias' cylinder caps)
        pts = [tuple(map(float, (centre[0] + x * cx, centre[1] + x * cy, centre[2] + z)))
               for (x, _y, z) in pp for (cx, cy) in rp]
        return (pd, rd, list(pk), list(rk), len(pp), len(rp), pts, None)
    pts = [tuple(map(float, (centre[0] + x * cx, centre[1] + x * cy, centre[2] + z)))
           for (cx, cy) in rp for (x, _y, z) in pp]
    return (rd, pd, list(rk), list(pk), len(rp), len(pp), pts, None)


def closed_polygons(polys):
    """The closed loops of curves given as polylines: a closed curve is one; open curves that meet end to end (within
    1/1000 of their size) are run together into one, each turned the way of the first. An open rest is closed by a
    straight line."""
    polys = [np.asarray(p, dtype=np.float64) for p in polys]
    allp = np.vstack(polys)
    tol = 1e-3 * float(np.linalg.norm(allp.max(axis=0) - allp.min(axis=0)))
    gap = lambda a, b: float(np.linalg.norm(a - b))
    rest = [p for p in polys if gap(p[0], p[-1]) > tol]
    out = [p for p in polys if gap(p[0], p[-1]) <= tol]
    if len(rest) < 2:
        return polys
    while rest:
        run = rest.pop(0)
        while gap(run[0], run[-1]) > tol:
            # the nearest free end to either end of the run (key: distance, which curve, turned, at the run's end)
            near = [(min((gap(run[-1], q[0]), j, False, True), (gap(run[-1], q[-1]), j, True, True),
                         (gap(run[0], q[-1]), j, False, False), (gap(run[0], q[0]), j, True, False)))
                    for j, q in enumerate(rest)]
            if not near or min(near)[0] > tol:
                break
            _d, j, turned, at_end = min(near)
            q = rest.pop(j)
            q = q[::-1] if turned else q
            run = np.vstack([run, q[1:]]) if at_end else np.vstack([q[:-1], run])
        out.append(run)
    return out


def curve_warp(P):
    """How far a curve's CVs leave a plane as Alias 2027.1's Set Planar measures it (alias_check/SET_PLANAR_2027.md): the plane of its first three CVs
    that are not in line, the largest angle in degrees between it and the line from the first CV to another one."""
    D = np.asarray(P, dtype=np.float64)
    D = D - D[0]
    L = np.linalg.norm(D, axis=1)
    far = L > 1e-9 * max(float(L.max()), 1e-300)
    D, L = D[far], L[far]
    for i in range(1, len(D)):
        n = np.cross(D[0], D[i])
        if np.linalg.norm(n) > 1e-6 * L[0] * L[i]:
            return float(np.degrees(np.arcsin(np.clip(np.abs(D @ n) / (L * np.linalg.norm(n)), 0.0, 1.0)).max()))
    return 0.0


def warped_plane(crv):
    """(point, normal) of the plane Alias 2027.1's Set Planar takes for one closed curve that is not quite flat: through its first CV, the normal the sum
    of the triangles from there over the CVs; above degree 1 the last CV before the closing one is left out (thirteen curves, exact)."""
    P = np.asarray(crv[2], dtype=np.float64)
    Q = P[1:-1 if crv[0] == 1 else -2] - P[0]
    n = np.cross(Q[:-1], Q[1:]).sum(axis=0)
    size = float(np.linalg.norm(n))
    return None if size <= 1e-9 * float(np.linalg.norm(Q, axis=1).max()) ** 2 else (P[0], n / size)


def _rounding(P):
    """How far points can be off because Blender keeps places in single precision: more the further from the origin (0.005 mm at 20 m)."""
    return 4.0 * 2.0 ** -24 * float(np.abs(P).max())


def corner_plane(curves):
    """(point, normal, how far off, angle in degrees) of the plane through three neighbouring corners of a loop of straight lines or edges, None
    when one of them is not straight or no corner is left. As Alias 2027.1's Set Planar (alias_check/SET_PLANAR_2027.md, 28 loops); which corner
    it takes was not found out: here the one that leaves the others off the least. The angle: a corner off the plane seen from the farther one of its
    neighbours, the largest."""
    ends = []
    for c in curves:
        P = np.asarray(c[2], dtype=np.float64)
        d = P[-1] - P[0]
        size = float(np.linalg.norm(d))
        if size <= 1e-12 or float(np.linalg.norm(np.cross(P - P[0], d / size), axis=1).max()) > 1e-7 * size + _rounding(P):
            return None
        ends.append(np.array([P[0], P[-1]]))
    run = closed_polygons(ends)
    if len(run) != 1 or len(run[0]) < 4:
        return None
    C, best = run[0][:-1], None
    for i in range(len(C)):
        a, b = C[i - 1] - C[i], C[(i + 1) % len(C)] - C[i]
        n = np.cross(a, b)
        size = float(np.linalg.norm(n))
        if size <= 1e-3 * float(np.linalg.norm(a) * np.linalg.norm(b)):                 # (nearly in line)
            continue
        D = np.abs((C - C[i]) @ (n / size))
        if best is None or D.max() < best[2]:
            far = np.maximum(np.linalg.norm(C - np.roll(C, 1, axis=0), axis=1), np.linalg.norm(C - np.roll(C, -1, axis=0), axis=1))
            best = (C[i], n / size, float(D.max()), math.degrees(math.asin(min(float((np.maximum(D - _rounding(C), 0.0) / far).max()), 1.0))))
    return best


def _loop_plane(sc, curves, corners=True):
    """(point, normal, how far off, the angle in radians that rounding can turn it by) of the plane of one closed curve, or of open curves
    that meet (corners: straight ones as corner_plane)."""
    P = np.vstack([np.array(sc.curve_polyline(c, 96)) for c in curves])
    c, n = (np.array(x) for x in sc.best_plane([tuple(p) for p in P]))
    off = float(np.abs((P - c) @ n).max())
    cvs = np.asarray(curves[0][2], dtype=np.float64)
    # (not a periodic curve: its CVs are wrapped)
    if len(curves) == 1 and np.linalg.norm(cvs[0] - cvs[-1]) <= 1e-6 * np.linalg.norm(np.ptp(cvs, axis=0)):
        c, n = warped_plane(curves[0]) or (c, n)
    elif corners and len(curves) > 1:
        flat = corner_plane(curves)
        if flat:
            c, n, off = flat[:3]
    wide = np.linalg.svd(P - P.mean(axis=0), compute_uv=False)[1] / math.sqrt(len(P))        # (about half its width)
    return c, n, max(off - _rounding(P), 0.0), _rounding(P) / max(float(wide), 1e-300)


def planar_loops(sc, curves):
    """The indices of the curves loop by loop: a closed curve alone, open ones with those they meet, each list in the curves' order."""
    ends = [(np.array(p[0]), np.array(p[-1])) for p in (sc.curve_polyline(c, 24) for c in curves)]
    allp = np.vstack([np.asarray(c[2], dtype=np.float64) for c in curves])
    tol = 1e-3 * float(np.linalg.norm(np.ptp(allp, axis=0)))            # (as closed_polygons)
    near = lambda a, b: float(np.linalg.norm(a - b)) <= tol
    loops = []
    for i, (a, b) in enumerate(ends):
        if near(a, b):
            loops.append([i])
            continue
        meet = [g for g in loops if any(near(p, q) for j in g if not near(*ends[j]) for p in ends[j] for q in (a, b))]
        loops = [g for g in loops if g not in meet] + [sorted(sum(meet, []) + [i])]
    return loops


def planar_sets(sc, curves, open_mm=PLANAR_OPEN_MM):
    """The indices of the curves plane by plane, as Alias 2027.1's Set Planar takes them: one surface for each plane. All together when some
    do not close (_planar refuses them). A loop of several lines or edges that is not quite flat keeps its holes (one case recorded): it may be
    turned by a degree."""
    sets, loops = [], planar_loops(sc, curves)
    tol = 1e-3 * float(np.linalg.norm(np.ptp(np.vstack([np.asarray(c[2], dtype=np.float64) for c in curves]), axis=0)))
    for g in loops if len(curves) > 1 else ():
        run = closed_polygons([np.array(sc.curve_polyline(curves[i], 24)) for i in g])
        if len(run) > 1 or float(np.linalg.norm(run[0][0] - run[0][-1])) > tol:
            return [list(range(len(curves)))]
    for g in loops:
        some = [curves[i] for i in g]
        c, n, off, slack = _loop_plane(sc, some)
        warped = len(g) > 1 and off * 1000 * _unit_m() > open_mm
        first = np.asarray(some[0][2][0], dtype=np.float64)
        for s in sets:
            turn = math.degrees(math.asin(min(float(np.linalg.norm(np.cross(n, s[1]))), 1.0)))
            way = first - s[4]
            beside = max(abs(float(way @ s[1])) - _rounding(np.array([first, s[4]])) - (off + s[5] if warped or s[6] else 0.0), 0.0)
            if (turn <= (PLANAR_TOL_ANGLE if warped or s[6] else PLANAR_SAME[0]) + math.degrees(slack + s[3])
                    and beside <= math.sin(math.radians(PLANAR_SAME[1])) * float(np.linalg.norm(way))):
                s[2].extend(g)
                break
        else:
            sets.append((c, n, list(g), slack, first, off, warped))
    return [sorted(s[2]) for s in sets]


def _planar_open_mm(inputs):
    """How far (mm) edges that meet may leave their common plane: as open curves; a trim edge is a curve fitted within the position tolerance, so
    a loop with one may be that far off without the edges being so (Surfcore's own limit)."""
    from .trimedge import _tolerances, is_trim
    trims = any(it[0] == "E" and is_trim(it[2]) for it in inputs)
    return max(PLANAR_OPEN_MM, 1.5 * _tolerances()[0] * 1000 * _unit_m()) if trims else PLANAR_OPEN_MM


def _planar(sc, curves, rule=None, open_mm=PLANAR_OPEN_MM):
    """Set Planar: a plane bounded by closed planar curves, or by open ones that meet end to end; the largest loop is
    the outer boundary. With the rule ALIAS2027B a curve that leaves its plane by more than 1 degree is refused, and one that does by less gets
    Alias' plane; several curves get the plane of the last one, and open ones that meet must be flat together (within open_mm). ALIAS2027C (surface
    edges, and curves since then): straight ones that meet get the plane through three corners, up to 1 degree."""
    allp = np.vstack([np.array(sc.curve_polyline(c, 96)) for c in curves])
    centre, nrm = sc.best_plane([tuple(p) for p in allp])
    centre, nrm = np.array(centre), np.array(nrm)
    cvs = None                                  # (rule B: the box Alias takes for the parameters is that of the CVs on the plane, its middle at 0.5)
    if rule in ("ALIAS2027B", "ALIAS2027C"):
        corners = rule == "ALIAS2027C"
        rule = "ALIAS2027"
        cvs = np.vstack([np.asarray(c[2], dtype=np.float64) for c in curves])
        if float(np.abs((allp - centre) @ nrm).max()) * 1000 * _unit_m() > PLANAR_TOL_MM:
            for c in curves:
                P = np.array(sc.curve_polyline(c, 96))
                off = float(np.abs((P - P.mean(axis=0)) @ np.linalg.svd(P - P.mean(axis=0), full_matrices=False)[2][2]).max()) * 1000 * _unit_m()
                if off > PLANAR_TOL_MM and curve_warp(c[2]) > PLANAR_TOL_ANGLE:
                    raise ValueError(f"the curve is not planar ({curve_warp(c[2]):.3g} degrees, up to {off:.3g} mm off its plane; as Alias, up to "
                                     f"{PLANAR_TOL_ANGLE:g} degree is taken)")
        for g in planar_loops(sc, curves):
            c, n, off, _slack = _loop_plane(sc, [curves[i] for i in g], corners)
            flat = corner_plane([curves[i] for i in g]) if corners and len(g) > 1 else None
            if flat and flat[3] > PLANAR_TOL_ANGLE:
                raise ValueError(f"the lines or edges are not planar together (a corner {flat[3]:.3g} degrees, {off * 1000 * _unit_m():.3g} mm off the "
                                 f"plane of its neighbours; up to {PLANAR_TOL_ANGLE:g} degree is taken)")
            if len(g) > 1 and not flat and off * 1000 * _unit_m() > open_mm:
                raise ValueError(f"the open curves or edges are not planar together (up to {off * 1000 * _unit_m():.3g} mm off their plane; as Alias)")
            if len(curves) - 1 in g:
                centre, nrm = c, n
        cvs = cvs - np.outer((cvs - centre) @ nrm, nrm)
    # Alias 2027.1 (alias_check/SET_PLANAR_2027.md): the normal is the one the largest curve runs clockwise
    # about; v follows a world axis projected into the plane, u = v x normal: Y on a plane facing mostly Z, X on one facing mostly Y, Z on one
    # facing mostly X (without the rule: Y, planes facing Y take u from X)
    polys = closed_polygons([np.array(sc.curve_polyline(c, 96)) for c in curves])
    areas = [float(np.dot(np.sum(np.cross(P, np.roll(P, -1, axis=0)), axis=0), nrm)) for P in polys]
    if areas[int(np.argmax(np.abs(areas)))] > 0:
        nrm = -nrm
    Y = np.array([0.0, 1.0, 0.0])
    if rule == "ALIAS2027":
        e2 = np.eye(3)[(int(np.argmax(np.abs(nrm))) + 2) % 3]
        e2 = e2 - nrm * (e2 @ nrm)
        e2 /= np.linalg.norm(e2)
        e1 = np.cross(e2, nrm)
    elif abs(nrm @ Y) < 0.9:
        e2 = Y - nrm * (Y @ nrm)
        e2 /= np.linalg.norm(e2)
        e1 = np.cross(e2, nrm)
    else:
        X = np.array([1.0, 0.0, 0.0])
        e1 = X - nrm * (X @ nrm)
        e1 /= np.linalg.norm(e1)
        e2 = np.cross(nrm, e1)
    xy = np.stack([(allp - centre) @ e1, (allp - centre) @ e2], axis=1)
    lo, hi = xy.min(axis=0), xy.max(axis=0)
    # exact extremes: refine each sampled extreme on the curve (golden section on the parameter)
    for crv in curves:
        k = crv[1]
        a0, b0 = float(k[crv[0]]), float(k[len(k) - crv[0] - 1])
        us = np.linspace(a0, b0, 400)
        P = np.array([sc.curve_eval(crv, float(u), 0)[0] for u in us]) - centre
        for ax, e in enumerate((e1, e2)):
            vals = P @ e
            for sign in (1.0, -1.0):
                i = int(np.argmax(sign * vals))
                lo_u, hi_u = us[max(i - 1, 0)], us[min(i + 1, len(us) - 1)]
                f = lambda u: sign * float((np.array(sc.curve_eval(crv, float(u), 0)[0]) - centre) @ e)
                g = (math.sqrt(5) - 1) / 2
                x1, x2 = hi_u - g * (hi_u - lo_u), lo_u + g * (hi_u - lo_u)
                for _ in range(60):
                    if f(x1) > f(x2):
                        hi_u, x2 = x2, x1
                        x1 = hi_u - g * (hi_u - lo_u)
                    else:
                        lo_u, x1 = x1, x2
                        x2 = lo_u + g * (hi_u - lo_u)
                v = sign * f(0.5 * (lo_u + hi_u))
                if sign > 0:
                    hi[ax] = max(hi[ax], v)
                else:
                    lo[ax] = min(lo[ax], v)
    # Alias: the plane is the curves' bounding rectangle grown by 0.5 % of its size on each side (degree 1 x 1,
    # 1 x 1 spans; alias_check/SET_PLANAR_2027.md)
    pad = (hi - lo) * 0.005 + 1e-12
    lo, hi = lo - pad, hi + pad
    c = lambda x, y: tuple(map(float, centre + e1 * x + e2 * y))
    surf = sc.bezier_surface(2, 2, [c(lo[0], lo[1]), c(lo[0], hi[1]), c(hi[0], lo[1]), c(hi[0], hi[1])])
    at, size = np.zeros(2), np.ones(2)
    if rule == "ALIAS2027":                     # Alias' parameters: 0.5 in the middle, one unit = 1.65 x the sides of the curves' box added up
        unit = 1.65 * float(np.ptp(allp if cvs is None else cvs, axis=0).sum())
        size = (hi - lo) / unit
        at = 0.5 - 0.5 * size
        if cvs is not None:
            mid = 0.5 * (cvs.min(axis=0) + cvs.max(axis=0)) - centre
            at = 0.5 + (lo - np.array([mid @ e1, mid @ e2])) / unit
        kn = [[float(a)] * 2 + [float(a + b)] * 2 for a, b in zip(at, size)]
        surf = (*surf[:2], *kn, *surf[4:])
    loops = []
    for p in closed_polygons([np.array(sc.curve_polyline(c, 24)) for c in curves]):
        p = p - centre
        uv = np.stack([(p @ e1 - lo[0]) / (hi[0] - lo[0]), (p @ e2 - lo[1]) / (hi[1] - lo[1])], axis=1)
        loops.append([list(map(float, q)) for q in at + uv * size])
    area = lambda l: abs(sum(l[k][0] * l[k - 1][1] - l[k - 1][0] * l[k][1] for k in range(len(l)))) / 2
    loops.sort(key=area, reverse=True)
    if len(curves) > 1 and area(loops[-1]) < 1e-9:
        raise ValueError("the curves do not form closed loops (their ends must meet)")
    off = float(np.abs((allp - centre) @ nrm).max()) * 1000 * _unit_m()          # (Alias says nothing)
    return surf, f"the boundary is up to {off:.3g} mm off its plane" if off > PLANAR_TOL_MM else "", loops


UNTRIM = "UNTRIM"      # a computed result says: no trim (an earlier one is removed)


CREASED_LATER = "the original has a crease now, the offset is not exact there"       # (what Alias does then is not recorded)


def creased(S):
    """Has a surface a crease over the scene's tangent tolerance? Alias 2027.1's Surface Offset refuses it (0.099 degrees: offset, 0.101: not)."""
    from . import sc
    from .filletkink import kinks
    return any(kinks(sc, S, max(float(bpy.context.scene.surfcore_tol_angle), 1e-3)))


def without_creases(op, ss):
    """The picked surfaces Alias' Surface Offset and Variable Surface Offset take; the creased ones are named in a warning."""
    bad = [o for o in ss if creased(surface_world(o.name))]
    if bad:
        op.report({'WARNING'}, f"Offset failed: kink(s) detected in {', '.join(o.name for o in bad)} (check your construction tolerances)")
    return [o for o in ss if o not in bad]


def offset_folds(spec, src, distance):
    """[a note] when the offset of the surface `src` turns over: it bends tighter toward that side than the offset's distance (within the trim, when the offset takes it)."""
    from . import sc
    from .importing import TRIM_KEY, _inside
    from .offsetrule import too_tight
    o = object_named(spec["surfaces"][0])
    loops = json.loads(o[TRIM_KEY])["loops"] if spec.get("create_trim", True) and o is not None and TRIM_KEY in o else None
    at = too_tight(sc, src, distance, loops, _inside)
    if at is None:
        return []
    mm = 1000.0 * _unit_m()
    return [f"the offset folds: the surface bends tighter (radius {at[0] * mm:.3g} mm) than the offset distance ({at[1] * mm:.4g} mm) toward that side near ("
            + ", ".join(f"{c * mm:.4g}" for c in at[2]) + ") mm; a smaller distance or the other side does not"]


def offset_trim(spec, src, off):
    """Trim loops of an offset surface (Alias' Create Trim, on by default): the original's loops, every point taken
    to the offset's nearest point (the foot of the offset's normal). The offset's parameters follow the chords along
    its middle lines, so the same (u, v) is not the same place on a curved surface (0.16 mm off at 5 mm, 0.4 mm at
    12 mm). UNTRIM when the original has no trim (or Create Trim is off)."""
    from .importing import TRIM_KEY
    o = object_named(spec["surfaces"][0])
    if not spec.get("create_trim", True) or o is None or TRIM_KEY not in o:
        return UNTRIM
    loops = json.loads(o[TRIM_KEY])["loops"]
    from .surfedit import nearest_uv
    at = nearest_uv(src, off)
    return [[list(at(p)) for p in lp] for lp in loops]


def _soft_again(ob):
    """Soft Proportional Modification with history on a rebuilt object: modified again, and what is built from the others of its set."""
    from .softmod import rebuilt
    others = rebuilt(ob)
    if others:
        update_builds_using(others)


def make_or_update(ob, spec, name, collections):
    """Create the surface (ob None) or recompute it from its curves."""
    from . import REPORT_KEY, create_cage, rebuild_display, to_local
    from .degree_ui import write_surface
    from .importing import TRIM_KEY
    res = _compute(spec)
    updating = ob is not None
    surf, note = res[0], res[1]
    if not np.isfinite(np.asarray(surf[6], dtype=np.float64)).all():       # (else an object that no tool can read stays behind)
        raise ValueError("no surface found for these inputs")
    loops = res[2] if len(res) > 2 else None
    change = None
    if ob is None:
        ob = create_cage(name, surf, collections)
    else:
        editbuild.remember(ob)
        surf, change, kept = handchange.adapt(ob, surf, spec)       # what was changed on it by hand stays
        if ob.mode == 'EDIT' and not editbuild.can_write(ob, len(surf[6])):
            return ob                                               # (built when Edit Mode is left)
        write_surface(ob, (*surf[:6], to_local(ob, surf[6]), surf[7]))
        note = "; ".join(x for x in (note, kept) if x)
    handchange.note(ob, spec, change)
    if updating:
        _soft_again(ob)
    ob[BUILD_KEY] = json.dumps(spec)
    ob[REPORT_KEY] = note
    if updating:
        filletcheck.rebuilt(ob, spec)
    if loops == UNTRIM:
        if TRIM_KEY in ob:
            del ob[TRIM_KEY]
    elif loops is not None:
        ob[TRIM_KEY] = json.dumps({"loops": loops})
    rebuild_display(ob)
    editbuild.remember(ob)
    contacts = res[3] if len(res) > 3 else None
    if updating and contacts and spec.get("retrim"):
        retrim_inputs(ob, spec["retrim"], contacts)
    return ob


def retrim_stamp():
    """The next number in the order in which fillets, corners ... trimmed their inputs (spec key "retrim_at")."""
    last = 0
    for o in bpy.data.objects:
        if BUILD_KEY in o and '"retrim_at"' in o[BUILD_KEY]:
            last = max(last, json.loads(o[BUILD_KEY]).get("retrim_at") or 0)
        if "sc_trim_history" in o:                # (Trim Surface: trimorder.py)
            last = max(last, json.loads(o["sc_trim_history"]).get("at") or 0)
    return last + 1


def record_retrim(fillet_ob, inputs, at=None):
    """Remember the inputs' trim loops from before the fillet trims them (for history updates), and when that was."""
    from .importing import TRIM_KEY
    spec = json.loads(fillet_ob[BUILD_KEY])
    spec["retrim_at"] = at or retrim_stamp()
    spec["retrim"] = {o.name: (json.loads(o[TRIM_KEY])["loops"] if TRIM_KEY in o else None) for o in inputs}
    fillet_ob[BUILD_KEY] = json.dumps(spec)


def retrim_inputs(fillet_ob, retrim, contacts):
    """History of a fillet with trimmed inputs (Alias: trim automatic): give each input its trim loops
    from before the fillet again and cut them at the new contact line, keeping the side away from the
    fillet's middle. Then the trims that Trim Surface made after the fillet come again (trimorder.py)."""
    from .trimorder import after_cut
    _retrim(fillet_ob, retrim, contacts)
    at = json.loads(fillet_ob[BUILD_KEY]).get("retrim_at")
    if at is not None:
        after_cut(retrim, at)


def _retrim(fillet_ob, retrim, contacts):
    from . import sc
    from .importing import TRIM_KEY
    from .surfedit import trim_with_uv
    if "_cuts" in contacts:                 # a chain of curves over several surfaces (chainrun.py)
        from .chainrun import cut_all
        cut_all(json.loads(fillet_ob[BUILD_KEY]), retrim, contacts["_cuts"])
        return
    if "_strip" in contacts:                # Tubular Offset (Automatic): cut the gap out again
        from .tuboffset import cut_strip
        ua, ub, mid = contacts["_strip"]
        for name, loops in retrim.items():
            o = object_named(name)
            if o is None:
                continue
            if loops:
                o[TRIM_KEY] = json.dumps({"loops": loops})
            elif TRIM_KEY in o:
                del o[TRIM_KEY]
            cut_strip(o, ua, ub, mid)
        return
    away = contacts.get("_away_uv")         # Ball Corner: per input a uv inside the piece that goes
    if away:
        for name, loops in retrim.items():
            o = object_named(name)
            if o is None or name not in contacts or name not in away:
                continue
            if loops:
                o[TRIM_KEY] = json.dumps({"loops": loops})
            elif TRIM_KEY in o:
                del o[TRIM_KEY]
            trim_with_uv(o, [tuple(p) for p in contacts[name]], tuple(away[name]), keep_click=False)
        return
    if "_keep_away" in contacts:            # Panel Gap: the side holding the gap's curve goes
        centre = contacts["_keep_away"]
    else:
        F = surface_world(fillet_ob.name)
        centre = sc.surface_eval(F, [(0.5 * (F[2][0] + F[2][-1]), 0.5 * (F[3][0] + F[3][-1]))])[0][0]
    for name, loops in retrim.items():
        o = object_named(name)
        if o is None or name not in contacts:
            continue
        if loops:
            o[TRIM_KEY] = json.dumps({"loops": loops})
        elif TRIM_KEY in o:
            del o[TRIM_KEY]
        S = surface_world(name)
        from .filletcut import goes_at
        trim_with_uv(o, [tuple(p) for p in contacts[name]], goes_at(sc, o, S, contacts[name], centre), keep_click=False)


def builds_using(name):
    out = []
    for o in bpy.data.objects:
        if BUILD_KEY in o:
            sp = json.loads(o[BUILD_KEY])
            if name in sp["curves"] or name in sp.get("surfaces", []) or name == sp.get("bound"):
                out.append(o)
            elif name in sp.get("meshes", []) and sp.get("auto_update", True):
                out.append(o)              # Mesh Collar (Auto Update) / Fit Scan: they follow their meshes
    return out


def mesh_inputs_used(names):
    """The names among `names` that are mesh inputs of builds with history (one pass over the objects)."""
    names = set(names)
    used = set()
    if not names:
        return used
    for o in bpy.data.objects:
        if BUILD_KEY in o and '"meshes"' in o[BUILD_KEY]:
            try:
                sp = json.loads(o[BUILD_KEY])
            except ValueError:
                continue
            if sp.get("auto_update", True):
                used |= names & set(sp.get("meshes", []))
    return used


_running = None                 # the history being rebuilt: {"plan": names, "cuts": {surface: [(order, loops)]}}


_built_from = {}        # session id of an object -> its shape when what is built from it was built last
_in_edit = {}           # the same for what was built while Edit Mode was on; built once more when that is left
_first = {}             # session id of a built object without BUILT_FROM -> what that would be: it was not built again since it was met first
BUILT_FROM = "surfcore_built_from"      # on a built object: the shapes of what it was built from last
_undone = False         # an undo or redo has just run: the next depsgraph update looks at everything that something is built from


def _shape(ob):
    """An object's place and stored values as one number (not whether its controls are shown, its report, its name)."""
    from . import CV_KEY, cage_array, is_surface
    from .curves import is_sc_curve
    from .history import keys_of
    # (CVs moved by hand are only in the mesh as long as the controls are on, not in sc_cv yet: cage_array has both)
    cvs = cage_array(ob).tobytes() if ob.type == 'MESH' and (is_surface(ob) or is_sc_curve(ob)) else b""
    if ob.type == 'CURVE':                    # Blender's own curves: their points are in no key
        return _number((tuple(x for r in ob.matrix_world for x in r), _own_curve(ob.data), repr(sorted(keys_of(ob).items(), key=str))))
    return _number((tuple(x for r in ob.matrix_world for x in r), cvs,
                    *(f"{k}={v!r}" for k, v in sorted(keys_of(ob).items())
                      if k not in ("sc_controls", "sc_report", "sc_own_name", "sc_comment", *handchange.KEYS) and not (cvs and k == CV_KEY))))


def _number(parts):
    """The same text for the same parts, also in another session."""
    h = hashlib.sha256()
    for p in parts:
        h.update(p if isinstance(p, bytes) else repr(p).encode("utf-8", "surrogatepass"))
        h.update(b"|")
    return h.hexdigest()[:24]


def _own_curve(cu):
    """The numbers of a Blender curve's splines."""
    def nums(some, *what):
        out = []
        for name, size in what:
            a = np.empty(size * len(some), dtype=np.float32)
            some.foreach_get(name, a)
            out.append(a.tobytes())
        return out
    return repr([(s.type, s.use_cyclic_u, s.use_endpoint_u, s.use_bezier_u, s.order_u, s.resolution_u, len(s.points), len(s.bezier_points),
                  nums(s.points, ("co", 4)), nums(s.bezier_points, ("co", 3), ("handle_left", 3), ("handle_right", 3))) for s in cu.splines])


def note_built(names):
    """What is built from these objects goes with their shapes as they are now."""
    edit = bpy.context.mode != 'OBJECT'       # (not everything can be built in Edit Mode: it comes when that is left)
    for ob in filter(None, map(object_named, names)):
        if edit:
            _in_edit[ob.session_uid] = _shape(ob)
        else:
            _in_edit.pop(ob.session_uid, None)
            _built_from[ob.session_uid] = _shape(ob)


def unused(obs):
    """Objects that nothing is built from have changed: what was once built from them says nothing about what will be (2026-12-26: a surface made
    from a curve that was then put back to where an older, deleted surface had been built from did not follow)."""
    for ob in obs:
        _built_from.pop(ob.session_uid, None)
        _in_edit.pop(ob.session_uid, None)


_QUOTED_NAMES = re.compile(r'"(?:[^"\\]|\\.)*"')       # the strings of a JSON text, with their quotes


def _sources(ob):
    """The objects one with history is built from, those that are there (names, sorted)."""
    try:
        spec = json.loads(ob[BUILD_KEY])
    except ValueError:
        return []
    out = {n for k in ("curves", "surfaces") for n in (spec.get(k) or ()) if isinstance(n, str)} | ({spec["bound"]} if spec.get("bound") else set())
    return sorted(n for n in out if object_named(n) is not None)


def _mark_of(ob, shapes):
    """The shapes of everything `ob` is built from as one text (shapes: {name: _shape}, filled here)."""
    names = _sources(ob)
    for n in names:
        if n not in shapes:
            shapes[n] = _shape(object_named(n))
    return _number(sorted(shapes[n] for n in names))       # (not by name: a renamed input is the same)


def mark_built(names):
    """These objects were just built: the shapes they were built from are written on them (BUILT_FROM). An undo step is made when a tool ends,
    before what is built from the changed objects follows, and Blender's undo leaves objects as they are that it takes for unchanged: only
    the object itself can tell after an undo whether it goes with its inputs."""
    shapes = {}
    for ob in filter(None, map(object_named, names)):
        if BUILD_KEY in ob and ob.mode != 'EDIT' and ob.library is None:
            mark = _mark_of(ob, shapes)
            if ob.get(BUILT_FROM) != mark:
                ob[BUILT_FROM] = mark
            ob.update_tag()                   # (so that Blender's undo knows that it was changed after the step)


def undone():
    """An undo or redo has run."""
    global _undone
    _undone = True


def after_undo(have):
    """The first depsgraph update after an undo or redo: which objects count as changed (`news`) is found out anew. What was built from an object
    and still goes with it by its mark stays (with what was changed on it by hand). Returns the changed ones that Blender does not
    report (`have`: those it does)."""
    global _undone
    if not _undone:
        return []
    _undone = False
    from . import BLEND_KEY, CORNER_KEY, LINK_KEY, SBLEND_KEY, is_curve, is_surface, names_in_use
    have, shapes, good, links = {o.name for o in have}, {}, {}, []
    keys = (LINK_KEY, SBLEND_KEY, CORNER_KEY, BLEND_KEY, "sc_trim_history", "sc_stitch", "sc_cos")
    for o in with_keys((BUILD_KEY, *keys)):
        if BUILD_KEY in o:
            fits = (o.get(BUILT_FROM) or _first.get(o.session_uid)) == _mark_of(o, shapes)
            for n in _sources(o):
                good[n] = good.get(n, True) and fits
            if fits and o.library is None:
                o.update_tag()                # (Blender put its values back, but does not always work out its place from them)
                for t in _trimmed_by(o):      # (and for the next undo, as update_builds_using)
                    if t.library is None:
                        t.update_tag()
        links += [o[key] for key in keys if isinstance(o.get(key), str)]
    links, edit = set(_QUOTED_NAMES.findall("\n".join(links))), bpy.context.mode != 'OBJECT'
    handchange.met(with_keys(handchange.LINKED), seams=True)
    _in_edit.clear()
    out = []
    for n in sorted(names_in_use() & set(bpy.data.objects.keys())):        # (its strings are names, options, letters)
        o = object_named(n)
        if o is None or not (is_surface(o) or is_curve(o)):
            continue
        if good.get(n) and json.dumps(n) not in links:
            (_in_edit if edit else _built_from)[o.session_uid] = shapes[n]
        elif n in good and not good[n] or n in have:       # (trims with history, blends ... have no mark: they come again when Blender reports it)
            _built_from.pop(o.session_uid, None)
            if n not in have:
                out.append(o)
        elif news([n]):
            out.append(o)
    return out


_met = set()            # session ids of the built objects met by first_met


def first_met(obs):
    """Objects with a history that Blender reports for the first time: what they were built from goes with them as it is now (else the first
    switch of its controls would count as a change). Not what is reported together with them: that may have changed."""
    new = [o for o in obs if BUILD_KEY in o and o.session_uid not in _met]
    if not new:
        return
    _met.update(o.session_uid for o in new)
    handchange.met(new)
    told, names = {o.name for o in obs}, set()
    for o in new:
        try:
            spec = json.loads(o[BUILD_KEY])
        except ValueError:
            continue
        names.update(n for k in ("curves", "surfaces") for n in (spec.get(k) or ()) if isinstance(n, str))
    note_built([n for n in names - told if (s := object_named(n)) is not None and s.session_uid not in _built_from])
    first_marks([o for o in new if not told & set(_sources(o))])


def first_marks(obs):
    """Objects with a history as they are when they are met first, in a file just opened or just made by their tool."""
    shapes = {}
    handchange.met(obs)
    for o in obs:
        if BUILD_KEY in o and BUILT_FROM not in o:
            _first[o.session_uid] = _mark_of(o, shapes)


def built_at(uid):
    """The shape of the object with this session id when what is built from it was built last, None when that is not known."""
    return _in_edit.get(uid, _built_from.get(uid))


def news(names):
    """The objects among `names` whose shape is another one than when their history ran last. Blender reports an object also when only its controls
    were switched, or when a tool put it back at Esc: what is built from it must not be built again then (a CV moved by hand on it was lost).
    In Edit Mode what counts is the shape built from there last (moved and undone: the one from before Edit Mode is no news, but was not built)."""
    obs, edit = [(n, object_named(n)) for n in names], bpy.context.mode != 'OBJECT'

    def new(ob):
        uid = ob.session_uid
        if uid in _in_edit:                   # (left with the shape it had before: nothing is out of date)
            now = _shape(ob)
            return _in_edit[uid] != now or not edit and _built_from.get(uid) != now
        return _built_from.get(uid) != _shape(ob)
    return [n for n, ob in obs if ob is None or new(ob)]


@objects_by_name(changes=True)
def update_builds_using(names, force=False, build=(), cuts=None):
    """`build`: objects whose own history was changed, built again first (also while rebuilds are suspended); `cuts`:
    {surface: (when, trims)} the trims it had before a tool that cuts it no longer (the later cuts come again).
    Rebuild what was built from the object(s) `names`, and what was built from that in turn, each once and after its
    inputs (history_plan). Surfaces trimmed by several fillets or corners are cut again by the later ones too. Returns the
    names of what was built."""
    global _running
    from . import REPORT_KEY
    from .history import HELD_KEY, defer
    from .surfedit import follow_cos
    names, some = [names] if isinstance(names, str) else list(dict.fromkeys(names)), _Some()
    if _running is not None:                      # a rebuilt object reports its change: its builds are still to come
        names = [n for n in names if n not in _running["plan"]]
        if not names:
            return []
    from . import history
    live = _running is None and not frozen and not force and not build and not history.handling       # (a tool tells of its change itself)
    if live and (fresh := news(names)):
        history.changes(fresh)
    if not frozen:
        note_built(names)
    for n in names:
        if some("sc_cos", n):
            _quietly("curves on surface", n, follow_cos)  # a surface's curves on surface move with it (not history: always)
    if not force:                                 # Suspend Rebuilds: remembered until Resume Rebuilds
        names = [n for n in names if not defer(n)]
    if not names and not build:
        return []
    if build and not force and defer(build[0]):
        for n in build[1:]:
            defer(n)
        plan = list(build)
    else:
        plan = history_plan(names, build, cuts)
    outer, _running = _running, {"plan": set(plan) | (_running["plan"] if _running else set()),
                                 "cuts": _running["cuts"] if _running else {}, "sides": _running["sides"] if _running else {}}
    for t, (at, loops) in (cuts or {}).items():
        _running["cuts"].setdefault(t, []).append((at - 0.5, loops))
    done, cut_too = [], {}
    try:
        for n in plan:
            o = object_named(n)
            if o is not None and BUILD_KEY in o:
                some.forget(o)
                if not frozen:
                    _cut_too(o, cut_too)
                _rebuild(o)
                o = object_named(n)       # (a set fillet with fewer surfaces may be gone)
                if o is not None and not (n in frozen or HELD_KEY in o or str(o.get(REPORT_KEY, "")).startswith("History: ")):
                    done.append(n)
                if not frozen:
                    note_built([n])
                if some("sc_cos", n):
                    _quietly("curves on surface", n, follow_cos)
    finally:
        cut, _running = [t for t in _running["cuts"] if t not in (cuts or {})], outer
    from .stitchseam import STITCH_KEY, update_history
    from .trimedge import follow_trims
    from .trimtool import HISTORY_KEY, update_trim_history
    for n in names + plan:
        if some(HISTORY_KEY, n):
            _quietly("trim history", n, update_trim_history)      # Trim Surface with Create History
        if some(STITCH_KEY, n):
            _quietly("stitch and seam history", n, update_history)
            some.n = None                                 # (it may have made or deleted some)
    if outer is None:
        filletcheck.settle()
        from .subdalign import lead
        _quietly("subdivision border", names + plan, lead)
    if cut and outer is None:                     # surfaces trimmed again: Freeform Blends on their trim edges
        _quietly("blends on trim edges", cut, lambda names: follow_trims(names, blends_only=True))
    mark_built(done)                              # (last: a fillet's inputs have their trims now)
    for n, quiet in cut_too.items():              # (as in mark_built: else an undo leaves them with the trims they have now)
        o = object_named(n)
        if o is not None and o.library is None and o.mode != 'EDIT':
            if quiet:
                note_built([n])
            o.update_tag()
    if live:
        history.gone_back()
    return plan


def _trimmed_by(ob):
    """The surfaces that `ob` trims again when it is built (a fillet, a corner ... with history)."""
    if '"retrim"' not in ob[BUILD_KEY]:
        return []
    try:
        names = json.loads(ob[BUILD_KEY]).get("retrim") or ()
    except ValueError:
        return []
    return [o for o in map(object_named, names) if o is not None]


def _cut_too(ob, out):
    """The surfaces that `ob` trims, {name: nothing that is built from it waits for a change of it}, into `out`."""
    for o in _trimmed_by(ob):
        if o.name not in out:
            out[o.name] = built_at(o.session_uid) == _shape(o)


class _Some:
    """Has any object of the file this key, with this name in it, or the object of this name itself? (Each of the followers walks through the whole
    file for every changed object: 1500 moved curves took 6 s, 3 s of them for that; 2026-12-26.) Asked again when objects came or went, and
    after a rebuild that may make or delete some or write such a key."""
    KEYS = "sc_cos", "sc_trim_history", "sc_stitch"
    PLAIN = {"EXTRUDE", "SKIN", "OFFSET", "REVOLVE", "RAIL", "SQUARE", "PLANAR", "FILLET", "BEVEL"}        # these write the object itself and trims

    def __init__(self):
        self.n, self.names = None, {}

    def forget(self, ob):
        """`ob` is about to be built again."""
        if not any(f'"tool": "{t}"' in ob[BUILD_KEY] for t in self.PLAIN):
            self.n = None

    def __call__(self, key, name):
        n = len(bpy.data.objects)
        if self.n != n:
            self.n, texts = n, {k: [] for k in self.KEYS}
            self.names = {k: set() for k in self.KEYS}
            for o in with_keys(self.KEYS):
                for k in self.KEYS:
                    if k in o:
                        texts[k].append(o[k] if isinstance(o[k], str) else "")
                        self.names[k].add(json.dumps(o.name))
            for k, t in texts.items():
                self.names[k].update(_QUOTED_NAMES.findall("\n".join(t)))
        return json.dumps(name) in self.names[key]


def _quietly(what, name, fn):
    try:
        fn(name)
    except (ValueError, KeyError) as e:
        print(f"surfcore: {what} of {name!r}: {e!r}")


frozen = set()          # objects that keep their shape now: Query Edit's first run only looks (history.py)


def _rebuild(o):
    """One object built again from its history; why it could not goes into its report."""
    from .history import held
    name = o.name
    if name in frozen or held(o):                 # (Suspend Selected: it waits for Resume Selected)
        return
    from . import REPORT_KEY
    from .curves import is_sc_curve
    from .importing import TRIM_KEY
    try:
        spec = json.loads(o[BUILD_KEY])
        if spec.get("tool") == "ARRAYCOPY":       # a copy made by Array / Path Array / Surface Array (arrays.py)
            from .arrays import update_copy
            update_copy(o, spec)
            return
        if spec.get("tool") == "SRFSUBDIV":       # a subdivision cage of NURBS to Subdiv (srfsubdiv.py)
            from .srfsubdiv import update
            update(o, spec)
            return
        if spec.get("tool") == "SURFEVAL" and not is_sc_curve(o):                 # a polyline of Visual
            from .surfeval import update
            update(o, spec)
            return
        if is_sc_curve(o):                        # a curve made by a curve tool (Combine Curves)
            from .curveedit import curve_state, update_curve_build
            update_curve_build(o, spec, _running["cuts"])
            if spec.get("tool") not in ("CURVEFILLET", "ALIGN", "PROJTAN"):       # made anew: not cut yet (Curve Fillet with Trim)
                _running["cuts"].setdefault(o.name, []).append((0, curve_state(o)))
            _soft_again(o)
            return
        at, cuts = spec.get("retrim_at"), _running["cuts"]
        if at is not None:                        # the surfaces it trims as the earlier cuts of this run left them
            earlier = set()
            for t in spec.get("retrim") or {}:
                before = [c for c in cuts.get(t, ()) if c[0] < at]
                if before:                        # (of the surfaces of one fillet the last: the first have not cut them all yet)
                    when, spec["retrim"][t] = max(reversed(before), key=lambda c: c[0])
                    earlier.add(when)
            mine = _sides(spec)
            if mine and any(all(x & y for x, y in zip(mine, s)) or all(x & y for x, y in zip(mine, s[::-1]))
                            for s in (_running["sides"].get(c) for c in earlier) if s):
                _open_earlier_cuts(spec, at)
        if spec.get("tool") == "FILLETSET":       # a set fillet: as many surfaces as the chain crosses now
            spec = sync_set_pieces(o, spec)
            if spec is None:                      # (this one is gone: the fillet has fewer surfaces now)
                return
        if spec.get("tool") == "SUBDNURBS":       # as many surfaces as the cage gives now
            from .subdsurf import sync
            spec = sync(o, spec, _running)
            if spec is None:
                return
        if spec.get("tool") == "OBJOFFSET" and spec.get("piece") is not None:
            from .objoffset import TrimmedAway, show_side
            try:
                make_or_update(o, spec, o.name, o.users_collection)
            except TrimmedAway:
                show_side(o, False)
                raise
            show_side(o, True)
        else:
            make_or_update(o, spec, o.name, o.users_collection)
        if at is not None:
            _running["sides"][at] = _sides(spec)
            never = _never_cut(spec)              # (their trims of now may be a later fillet's)
            for t, was in (spec.get("retrim") or {}).items():
                T = object_named(t)
                if T is not None:
                    cuts.setdefault(t, []).append((at, was if t in never else json.loads(T[TRIM_KEY])["loops"] if TRIM_KEY in T else None))
    except Exception as e:                        # one bad object must not stop the others
        o = object_named(name)            # (a set fillet with fewer surfaces may have deleted it before)
        if o is not None:
            o[REPORT_KEY] = f"History: {e}"
            filletcheck.forget(o)                 # (it stayed where it was, its inputs did not)
        if not isinstance(e, ValueError):
            print(f"surfcore: history of {name!r} failed: {e!r}")


def _sides(spec):
    """The names on both sides of a Surface Fillet, None for everything else."""
    if spec.get("tool") == "FILLETSET":
        return set(spec["set_a"]), set(spec["set_b"])
    return ({spec["surfaces"][0]}, {spec["surfaces"][1]}) if spec.get("tool") == "FILLET" else None


def _open_earlier_cuts(spec, at):
    """The trims `spec` begins with are those of an earlier fillet between the same surfaces: their edge lies along this one's contact
    lines, on them (the same radius: it is chance what counts as inside) or before them (a larger one). Opened to just beyond them as
    when the fillet was made (filletcut.py), once in a history run for all surfaces of the fillet."""
    from . import sc
    known = _running.setdefault("opened", {})
    if at not in known:
        surfs, one = [surface_world(n) for n in spec["surfaces"]], dict(spec)
        if spec["tool"] == "FILLETSET":
            known[at] = _open_old_set_cuts(sc, one, surfs, spec["sides_a"], spec["sides_b"])
        else:
            known[at] = _open_old_cuts(sc, *surfs[:2], [bpy.data.objects[n] for n in spec["surfaces"][:2]], one)
    for n, loops in known[at].items():
        if n in spec["retrim"]:
            spec["retrim"][n] = loops


def _never_cut(spec):
    """The inputs of a set fillet that none of its surfaces touches: they are in its history, but it does not trim them."""
    if spec.get("tool") != "FILLETSET" or not spec.get("retrim"):
        return []
    from . import sc
    res = _fillet_sets_cached(sc, spec, [surface_world(n) for n in spec["surfaces"]])
    touched = {n for i in range(len(res)) for n in set_contacts(spec, res, i)}
    return [n for n in spec["retrim"] if n not in touched]


def history_plan(names, build=(), cuts=None):
    """The names of everything to build again when the objects `names` have changed, inputs before what is built from
    them. A fillet or corner that trims a surface begins with that surface's trims from before it, so the ones that trimmed
    the same surface later (retrim_at) are built again as well, in the order they were made."""
    from .surfedit import COS_KEY
    uses, specs, cos = {}, {}, {}
    for o in with_keys((COS_KEY, BUILD_KEY)):
        try:
            if COS_KEY in o:
                cos[o.name] = json.loads(o[COS_KEY]).get("surface")
            if BUILD_KEY not in o:
                continue
            sp = json.loads(o[BUILD_KEY])
        except (ValueError, AttributeError):
            continue
        specs[o.name] = sp
        uses[o.name] = {*sp.get("curves", []), *sp.get("surfaces", [])} | ({sp["bound"]} if sp.get("bound") else set())
        if sp.get("auto_update", True):           # Mesh Collar (Auto Update) / Fit Scan: they follow their meshes
            uses[o.name] |= set(sp.get("meshes", []))
    from .trimedge import on_trims_of
    users, cutters, on_trims = {}, {}, {}
    for n, u in uses.items():
        u |= {cos[c] for c in u if cos.get(c)}    # a curve on surface goes with its surface
        u.discard(n)
        for x in u:
            users.setdefault(x, []).append(n)
        if specs[n].get("retrim_at") is not None:
            for t in specs[n].get("retrim") or {}:
                cutters.setdefault(t, []).append((specs[n]["retrim_at"], n))
        for t in on_trims_of(specs[n]):
            on_trims.setdefault(t, []).append(n)
    after = {n: set() for n in uses}              # n: what must be built before it
    for t, ns in on_trims.items():                # what stands on a trim edge follows the fillets that trim the surface
        for n in ns:
            for _at, c in cutters.get(t, ()):
                if c != n and c not in uses[n] and n not in uses[c]:
                    users.setdefault(c, []).append(n)
                    after[n].add(c)
    for c in cutters.values():
        for at, n in c:
            after[n] |= {m for at2, m in c if at2 < at}
    trims = {n for n, sp in specs.items() if sp.get("tool") == "CURVEFILLET" and sp.get("retrim")}
    for t in {t for n in trims for t in specs[n]["retrim"]}:         # curves cut by Curve Fillet: their shape changes, what is
        mine = {n for _at, n in cutters[t]}                          # built from them comes after the last cut
        for m in users.get(t, ()):
            if m not in mine:
                after[m] |= {n for n in mine if m not in uses[n]}
    plan = {n for n in build if n in specs}        # (their own history was changed)
    todo = [*names, *plan]
    for t, (at, _loops) in (cuts or {}).items():  # a surface a tool no longer cuts: the later cuts come again
        for at2, m in cutters.get(t, ()):
            if at2 > at and m not in plan:
                plan.add(m)
                todo.append(m)
    while todo:
        x = todo.pop()
        more = list(users.get(x, ()))
        if x in plan:
            at = specs[x].get("retrim_at")
            more += [m for t in specs[x].get("retrim") or {} if at is not None for at2, m in cutters.get(t, ()) if at2 > at]
            more += [m for t in specs[x]["retrim"] for m in users[t]] if x in trims else []
        for m in more:
            if m not in plan:                     # (also one that is among the changed ones: moved with one of its inputs, back after an undo)
                plan.add(m)
                todo.append(m)
    out, rank = [], {n: i for i, n in enumerate(specs)}
    left = sorted(plan, key=lambda n: (specs[n].get("retrim_at") or 0, rank[n]))
    while left:
        ready = next((n for n in left if not ((uses[n] | after[n]) & set(left) - {n})), left[0])     # (a ring: as it comes)
        out.append(ready)
        left.remove(ready)
    return out


# --------------------------------------------------------------------------- operators

AXES = [("X", "X", ""), ("Y", "Y", ""), ("Z", "Z", "")]
VEC = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}


def _revolve_periodic(sc, prof, origin, axis, sweep, deg, spans):
    """Revolve with Periodic on (Alias 2027 help; prefs mo_revolve_periodic 0, degree 5, spans 12): a full turn as
    Alias' periodic circle (`_unit_ring`: non-rational, smooth all round) of that degree and spans times the
    profile's CVs; U along the profile (its knots normalized), V around, as the ordinary Revolve."""
    rd, rk, rp = _unit_ring(sc, deg, spans)
    pd, pk, pp, pw = prof
    pk = [float(x) for x in pk]
    k0, k1 = pk[0], pk[-1]
    pk = [(x - k0) / ((k1 - k0) or 1.0) for x in pk]
    o = np.asarray(origin, dtype=np.float64)
    a = np.asarray(axis, dtype=np.float64)
    a = a / (np.linalg.norm(a) or 1.0)
    sgn = -1.0 if sweep < 0 else 1.0
    pts, w = [], []
    for i, q in enumerate(pp):
        q = np.asarray(q, dtype=np.float64)
        foot = o + a * float(np.dot(q - o, a))
        rv = q - foot
        e2 = np.cross(a, rv)
        for cx, cy in rp:
            pts.append(tuple(map(float, foot + rv * cx + e2 * (sgn * cy))))
            if pw is not None:
                w.append(float(pw[i]))
    return (pd, rd, pk, list(rk), len(pp), len(rp), pts, w if pw is not None else None)


def _revolve_rational(prof, origin, axis, sweep, degree=2, pitch=0.0, start=0.0):
    """Revolve with Rational (Alias 2027 help: with the Rational settings of Construction Options "the revolve will be created with weighted
    CVs", exact circles; Periodic not available): the standard rational arc, degree 2, one piece per 90 degrees or less with double knots, the
    middle CVs pushed out by 1 / cos(half the piece) and weighted cos(half the piece), times the profile's CVs (their weights kept). U along the
    profile (its knots normalized), V around, as the ordinary Revolve.
    degree: the arc raised to it, as Alias 2027.1 does with Degree (alias_check/REVOLVE_2027.md). pitch: the length the full turn moves AGAINST the
    axis (Alias), each piece's CVs so that the share of the angle reached at its Greville parameters is met; start: the angle (degrees) the
    surface begins at, for the pitch only (`_revolve_segment` turns it)."""
    pd, pk, pp, pw = prof
    pk = [float(x) for x in pk]
    k0, k1 = pk[0], pk[-1]
    pk = [(x - k0) / ((k1 - k0) or 1.0) for x in pk]
    n = max(1, int(math.ceil(abs(sweep) / 90.0 - 1e-9)))
    d = math.radians(sweep) / n
    ring, rw = [], []
    for j in range(n):
        a0 = j * d
        if j == 0:
            ring.append((1.0, 0.0))
            rw.append(1.0)
        c = math.cos(d / 2.0)
        ring += [(math.cos(a0 + d / 2.0) / c, math.sin(a0 + d / 2.0) / c), (math.cos(a0 + d), math.sin(a0 + d))]
        rw += [c, 1.0]
    p = max(2, int(degree))
    H = np.array([(x * w_, y * w_, w_) for (x, y), w_ in zip(ring, rw)])
    for q in range(2, p):                       # raised piece by piece
        out = [H[0]]
        for j in range(n):
            B = H[j * q:j * q + q + 1]
            out += [B[i - 1] * i / (q + 1.0) + B[min(i, q)] * (1.0 - i / (q + 1.0)) for i in range(1, q + 2)]
        H = np.array(out)
    ring, rw = [(x / w_, y / w_) for x, y, w_ in H], [float(w_) for w_ in H[:, 2]]
    lift = np.zeros(len(ring))
    if pitch:
        t = np.arange(p + 1) / p
        B = np.array([[math.comb(p, i) * u ** i * (1.0 - u) ** (p - i) for i in range(p + 1)] for u in t])
        h = H[:p + 1]
        X = B @ h
        turned = np.arctan2(X[:, 1], X[:, 0]) / d
        c = np.linalg.solve(B * h[:, 2][None, :], X[:, 2] * turned)
        for j in range(n):
            lift[j * p:(j + 1) * p + 1] = -pitch * (start + math.degrees(d) * (j + c)) / 360.0
    kv = [0.0] * (p + 1) + [j / n for j in range(1, n) for _i in range(p)] + [1.0] * (p + 1)
    o = np.asarray(origin, dtype=np.float64)
    a = np.asarray(axis, dtype=np.float64)
    a = a / (np.linalg.norm(a) or 1.0)
    pts, w = [], []
    for i, q in enumerate(pp):
        q = np.asarray(q, dtype=np.float64)
        foot = o + a * float(np.dot(q - o, a))
        rv = q - foot
        e2 = np.cross(a, rv)
        for (cx, cy), wj, up in zip(ring, rw, lift):
            pts.append(tuple(map(float, foot + rv * cx + e2 * cy + a * up)))
            w.append(wj * (1.0 if pw is None else float(pw[i])))
    return (pd, p, pk, kv, len(pp), len(ring), pts, w)


def _revolve_segment(S, spec):
    """Revolve Segments / Pitch (Alias): the segment turned by its start angle about the axis and, with a pitch,
    lifted along the axis by pitch x angle / 360 (linear in the sweep parameter: exact at the Greville points)."""
    du, dv, ku, kv, nu, nv, pts, w = S
    o = np.array(spec["origin"], dtype=np.float64)
    a = np.array(spec["axis"], dtype=np.float64)
    a /= np.linalg.norm(a) or 1.0
    th = np.radians(spec.get("start", 0.0))
    K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    R = np.eye(3) + np.sin(th) * K + (1 - np.cos(th)) * (K @ K)
    P = (np.asarray(pts, dtype=np.float64) - o) @ R.T + o
    pitch = float(spec.get("pitch", 0.0))
    if pitch:
        kv_ = [float(x) for x in kv]
        g = np.array([sum(kv_[j + 1:j + dv + 1]) / dv for j in range(nv)])
        g = (g - kv_[0]) / ((kv_[-1] - kv_[0]) or 1.0)
        ang = spec.get("start", 0.0) + g * spec["sweep"]
        lift = (-pitch if spec.get("rule") == "ALIAS2027" else pitch) * ang / 360.0        # (Alias 2027.1: against the axis)
        P = P + np.tile(lift, nu)[:, None] * a[None, :]
    return (du, dv, ku, kv, nu, nv, [tuple(map(float, p)) for p in P], w)


class _CurveTool:
    bl_options = {'REGISTER', 'UNDO'}
    need = 1

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def run(self, context, spec_for, name, groups):
        made = []
        for grp in groups:
            spec = spec_for(grp)
            try:
                ob = make_or_update(None, spec, name(grp) if callable(name) else name, grp[0].users_collection)
            except ValueError as e:
                self.report({'WARNING'}, f"{self.bl_label}: {e}")
                continue
            made.append(ob)
        if not made:
            return {'CANCELLED'}
        for o in context.selected_objects:
            o.select_set(False)
        for o in made:
            o.select_set(True)
        context.view_layer.objects.active = made[-1]
        from . import sync_display_selection
        sync_display_selection(context.view_layer)
        notes = [o.get("sc_report", "") for o in made if o.get("sc_report") and not o["sc_report"].startswith("Single Span")]
        self.report({'INFO'}, f"{self.bl_label}: {len(made)} surface(s)" + (f" ({'; '.join(notes)})" if notes else ""))
        return {'FINISHED'}


class SURFCORE_OT_extrude(_CurveTool, bpy.types.Operator):
    """Extrude: each picked curve moved along a direction (with history)"""
    bl_idname = "surfcore.extrude"
    bl_label = "Extrude"

    direction: EnumProperty(name="Direction", items=[("NORMAL", "Curve normal", "Perpendicular to the curve's plane"),
                                                    ("X", "X", ""), ("Y", "Y", ""), ("Z", "Z", ""),
                                                    ("PICKED", "Picked Vector", "Along a construction vector "
                                                                                "(Alias' Picked vector)")],
                          default="NORMAL")
    picked_vector: bpy.props.StringProperty(name="Vector",
                                            description="Direction Picked Vector: the name of a construction vector")
    distance: FloatProperty(name="Distance", default=0.0,
                            description="Height along the direction (0 = the length of the curve's bounding box); "
                                        "with an angle the end curve is shifted sideways by Distance * tan(Angle)")
    angle: FloatProperty(name="Angle", default=0.0, min=-89.0, max=89.0,
                         description="Tilt of the extrusion away from the direction (0 = straight, as Alias)")
    tilt_toward: EnumProperty(name="Tilt Toward", items=AXES, default="X",
                              description="Axis the extrusion tilts toward")
    flip: bpy.props.BoolProperty(name="Flip", default=False)
    along: EnumProperty(name="Along", items=[
        ("DIRECTION", "Direction", "Each curve moved along a direction (Surfcore)"),
        ("PATH", "Path", "Alias' Extrude: the profile curves swept along the path curve picked last")],
        default="DIRECTION")
    style: EnumProperty(name="Style", items=[
        ("TUBE", "Tube", "The profile turns with the path, keeping its angle to it"),
        ("FLAT", "Flat", "The profile keeps its orientation (exact)")], default="TUBE")
    caps: bpy.props.BoolProperty(name="Create caps", default=False,
                                 description="Alias' Extrude option (off): closed planar profiles get a planar cap "
                                             "(Set Planar) at both ends")

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "caps")
        lay.prop(self, "along")
        if self.along == "PATH":
            lay.prop(self, "style")
            return
        lay.prop(self, "direction")
        if self.direction == "PICKED":
            lay.prop_search(self, "picked_vector", context.scene, "objects")
        for p in ("distance", "angle", "tilt_toward", "flip"):
            lay.prop(self, p)

    def execute(self, context):
        import numpy as np
        curves = _input_curves(context)
        pv = None
        if self.along == "DIRECTION" and self.direction == "PICKED":
            vo = object_named(self.picked_vector)
            if vo is None or vo.get("sc_construction") != "VECTOR":
                self.report({'INFO'}, "Extrude: Picked Vector needs the name of a construction vector")
                return {'CANCELLED'}
            pv = np.array(vo.matrix_world.col[2][:3], dtype=np.float64)
            pv /= np.linalg.norm(pv) or 1.0
        if not curves:
            self.report({'INFO'}, "Pick one or more curves first")
            return {'CANCELLED'}
        if self.along == "PATH":
            if len(curves) < 2:
                self.report({'INFO'}, "Extrude along a path: pick the profile curve(s), then the path curve")
                return {'CANCELLED'}
            sc_ = context.scene
            tol = max(float(getattr(sc_, "surfcore_tol_position", 1e-5)), 1e-9)
            path = curves[-1]
            return self.run(context, lambda g: {"tool": "EXTRUDEPATH", "curves": [g[0].name, path.name],
                                                "style": self.style, "tol": tol}, "extrude",
                            [[c] for c in curves[:-1]])

        def spec_for(grp):
            pts = np.array(curve_world(grp[0])[2], dtype=np.float64)
            size = float(np.linalg.norm(pts.max(axis=0) - pts.min(axis=0))) or 1.0
            if self.direction == "NORMAL":
                c = pts - pts.mean(axis=0)
                _u, s_, vt = np.linalg.svd(c, full_matrices=True)
                straight = len(s_) < 2 or s_[1] <= 1e-9 * max(s_[0], 1e-300)
                if straight:            # a line has no plane: extrude along Z (or Y for a vertical line)
                    n = np.array([0.0, 0.0, 1.0]) if abs(vt[0][2]) < 0.9 else np.array([0.0, 1.0, 0.0])
                else:                   # the SVD's sign is arbitrary (it changed with the unit scale and the curve's
                    n = vt[2]           # direction): the normal's largest component points up its axis
                    i = max((2, 1, 0), key=lambda j: round(abs(float(n[j])), 6))
                    n = -n if n[i] < 0 else n
            elif self.direction == "PICKED":
                n = pv
            else:
                n = np.array(VEC[self.direction])
            d = self.distance or size
            v = n * d
            if self.angle:
                n = n / (np.linalg.norm(n) or 1.0)
                axes = ["X", "Y", "Z"]
                i0 = axes.index(self.tilt_toward)
                t = None
                for j in range(3):          # the chosen axis, or the next one if it is (nearly) along n
                    a = np.array(VEC[axes[(i0 + j) % 3]])
                    p = a - n * float(a @ n)
                    if np.linalg.norm(p) > 1e-6:
                        t = p / np.linalg.norm(p)
                        break
                v = v + t * d * np.tan(np.radians(self.angle))
            v = v * (-1 if self.flip else 1)
            return {"tool": "EXTRUDE", "curves": [grp[0].name], "vector": [float(x) for x in v]}
        res = self.run(context, spec_for, "extrude", [[c] for c in curves])
        if self.caps and res == {'FINISHED'}:
            vec = {}
            for o in context.selected_objects:
                sp = json.loads(o[BUILD_KEY]) if BUILD_KEY in o else {}
                if sp.get("tool") == "EXTRUDE":
                    vec[sp["curves"][0]] = sp["vector"]
            self._caps(context, [c for c in curves if c.name in vec], [vec[c.name] for c in curves if c.name in vec])
        return res

    def _caps(self, context, curves, vectors):
        """Planar caps (with history) at both ends of each closed planar profile's extrusion."""
        from . import sc
        made, skipped = [], 0
        for c, v in zip(curves, vectors):
            crv = curve_world(c)
            P = np.array(crv[2], dtype=np.float64)
            kn, d = crv[1], crv[0]               # the ends on the curve (a periodic curve's first and last CVs differ)
            ends = [np.array(sc.curve_eval(crv, float(t), 0)[0]) for t in (kn[d], kn[len(kn) - d - 1])]
            if np.linalg.norm(ends[0] - ends[1]) > 1e-6 * max(float(np.ptp(P, axis=0).max()), 1e-12):
                skipped += 1
                continue
            for spec in ({"tool": "PLANAR", "curves": [c.name]},
                         {"tool": "PLANAR", "curves": [c.name], "offset": [float(x) for x in v]}):
                try:
                    made.append(make_or_update(None, spec, "cap", c.users_collection))
                except ValueError:
                    skipped += 1
        for o in made:
            o.select_set(True)
        from . import sync_display_selection
        sync_display_selection(context.view_layer)
        if made or skipped:
            self.report({'INFO'}, f"Extrude: {len(made)} cap(s)" + (f", {skipped} profile(s) not closed or not "
                                                                    "planar (no cap)" if skipped else ""))


class SURFCORE_OT_revolve(_CurveTool, bpy.types.Operator):
    """Revolve: each picked curve about an axis through its pivot (Alias: 360, degree 5, 1 span, axis X)"""
    bl_idname = "surfcore.revolve"
    bl_label = "Revolve"

    axis_space: EnumProperty(name="Axis Options", items=[
        ("LOCAL", "Local", "The axis through the curve's pivot (Alias' default)"),
        ("GLOBAL", "Global", "The axis through the origin (the construction plane's, when one is set)"),
        ("PICKED", "Picked Vector", "About a construction vector: its line is the axis (Alias' Picked vector)")],
        default="LOCAL")
    axis: EnumProperty(name="Axis", items=AXES, default="X")
    picked_vector: bpy.props.StringProperty(name="Vector",
                                            description="Picked Vector: the name of a construction vector (Trim "
                                                        "Surface's Retain Vector makes one)")
    sweep: FloatProperty(name="Sweep Angle", default=360.0, min=-3600.0, max=3600.0,
                         description="The total angle (above 360 only with a Pitch: a spring)")
    segments: IntProperty(name="Segments", default=1, min=1, max=64,
                          description="Surfaces the sweep is divided into, each the same angle (Alias: 1)")
    per_segment: FloatProperty(name="Per Segment", default=360.0, min=1.0, max=360.0,
                               description="Sweep angle of each segment, instead of Segments when it is less than theirs; what "
                                           "is left over goes into a smaller last surface (Alias: 360)")
    degree: IntProperty(name="Degree", default=5, min=1, max=9)
    spans: IntProperty(name="Spans", default=1, min=1, max=64, description="Spans per segment")
    pitch: FloatProperty(name="Pitch", default=0.0, unit='LENGTH',
                         description="Displacement per full revolution (a helix; Alias: 0). A positive pitch runs against the axis, as in Alias")
    periodic: bpy.props.BoolProperty(name="Periodic", default=False,
                                     description="A full turn as one periodic surface, smooth all round (Alias: off; "
                                                 "only for 360 degrees, one segment, no pitch)")
    periodic_degree: IntProperty(name="Periodic Degree", default=5, min=2, max=9,
                                 description="Degree around the axis with Periodic (Alias default 5)")
    periodic_spans: IntProperty(name="Periodic Spans", default=12, min=3, max=64,
                                description="Spans around the axis with Periodic (Alias default 12)")
    rational: bpy.props.BoolProperty(name="Rational", default=False,
                                     description="Weighted CVs: exact circles, one piece per 90 degrees or less in the chosen Degree (2 or more); "
                                                 "Periodic and Spans do not apply (Alias: the Rational settings of Construction Options, off)")
    sc_axis: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})      # where the axis was: the curve may move later
    __annotations__["chain_select"] = chain_props()["chain_select"]         # (Alias' mo_revolve_chain_select: off)

    def draw(self, context):
        col = self.layout.column()
        col.prop(self, "chain_select")
        col.prop(self, "axis_space")
        if self.axis_space == "PICKED":
            col.prop_search(self, "picked_vector", context.scene, "objects")
        else:
            col.prop(self, "axis")
        for p in ("sweep", "per_segment", "segments", "rational") + (() if self.rational else ("periodic",)):
            col.prop(self, p)
        if self.rational:                       # Alias: Periodic is not available with Rational
            col.prop(self, "degree")
        elif self.periodic:
            col.prop(self, "periodic_degree")
            col.prop(self, "periodic_spans")
        else:
            col.prop(self, "degree")
            col.prop(self, "spans")
        col.prop(self, "pitch")

    def execute(self, context):
        curves = _input_curves(context)
        if not curves:
            self.report({'INFO'}, "Pick one or more curves first")
            return {'CANCELLED'}
        if abs(self.sweep) > 360.0 + 1e-9 and not self.pitch:
            self.report({'INFO'}, "Revolve: a sweep above 360 degrees needs a Pitch (Alias)")
            return {'CANCELLED'}
        n = max(1, self.segments, int(np.ceil(abs(self.sweep) / 360.0 - 1e-9)))   # a segment turns 360 at most
        step = self.sweep / n
        if self.per_segment < abs(step) - 1e-6:
            n = int(np.ceil(abs(self.sweep) / self.per_segment - 1e-6))
            step = float(np.copysign(self.per_segment, self.sweep))
        axis = np.array(VEC[self.axis], dtype=np.float64)
        origin0 = np.zeros(3)
        if self.axis_space == "GLOBAL":
            from .evaluate import cplane
            cp = cplane(context.scene)
            if cp is not None:                  # Alias: the construction plane's origin and axes
                M = np.array(list(context.scene["sc_cplane"]), dtype=np.float64).reshape(4, 4)
                origin0 = M[:3, 3]
                axis = M[:3, :3] @ axis
                axis /= np.linalg.norm(axis) or 1.0
        elif self.axis_space == "PICKED":
            vo = object_named(self.picked_vector)
            if vo is None or vo.get("sc_construction") != "VECTOR":
                self.report({'INFO'}, "Revolve: Picked Vector needs the name of a construction vector")
                return {'CANCELLED'}
            origin0 = np.array(vo.matrix_world.translation, dtype=np.float64)
            axis = np.array(vo.matrix_world.col[2][:3], dtype=np.float64)
            axis /= np.linalg.norm(axis) or 1.0

        key = f"{self.axis_space}|{self.axis}|{self.picked_vector if self.axis_space == 'PICKED' else ''}"
        known = json.loads(self.sc_axis).get(key, {}) if self.sc_axis else {}
        used, pivot = {}, {}
        if self.chain_select:                   # Chain Select: every curve tangent-continuous with a picked one, revolved
            from .curves import is_sc_curve     # about the same axis (Local: through the picked curve's pivot; not compared with Alias)
            from .trimtool import chain_of
            for c in [c for c in curves if is_sc_curve(c)]:
                for o in chain_of(context, c):
                    if o not in curves:
                        curves.append(o)
                        pivot[o.name] = c

        def spec_for(grp):
            o, k = grp[0], grp[1]
            org = list(pivot.get(o.name, o).matrix_world.translation) if self.axis_space == "LOCAL" else [float(x) for x in origin0]
            org, ax = used[o.name] = known.get(o.name) or [org, [float(x) for x in axis]]
            self.sc_axis = json.dumps({key: used})
            seg = step if k < n - 1 else self.sweep - step * (n - 1)
            spec = {"tool": "REVOLVE", "rule": "ALIAS2027", "curves": [o.name], "origin": org, "axis": ax,
                    "sweep": seg, "degree": self.degree, "spans": self.spans, "start": k * step,
                    "pitch": self.pitch}
            if periodic:
                spec["periodic"] = [self.periodic_degree, self.periodic_spans]
            if self.rational:
                spec["rational"] = True
            return spec
        periodic = self.periodic and n == 1 and abs(abs(self.sweep) - 360.0) < 1e-9 and not self.pitch and not self.rational
        if self.periodic and not periodic:
            self.report({'INFO'}, "Revolve: Periodic needs a full 360 degree turn in one segment without pitch; "
                                  "built open")
        return self.run(context, spec_for, "revolve", [[c, k] for c in curves for k in range(n)])


SKIN_FLOW = [("DEFAULT", "Default", "At the closest point from one curve's end to the other curve: the longer curve is used up to there"),
             ("EXTEND", "Extend", "The shorter curve is extended until it lies square to the other curve's end point"),
             ("CONNECT", "Connect Ends", "From end point to end point (Alias' default)")]


def picked_inputs(context):
    """The picked curves and surface edges in pick order: ["C", curve] / ["E", surface, edge]."""
    from .edges import edge_key, picked
    items = [(o.name, ["C", o.name]) for o in _input_curves(context)]
    items += [(edge_key(e), ["E", e[0], e[1]]) for e in picked(context.scene) if e[0] in bpy.data.objects]
    order = {n: i for i, n in enumerate(_pick_order)}
    return [it[1] for it in sorted(items, key=lambda it: order.get(it[0], -1))]


class SURFCORE_OT_skin(_CurveTool, bpy.types.Operator):
    """Skin: two curves clicked one after the other give a surface, the next two another one; several curves picked at once (before the tool or with a box) give one surface through all of them"""
    bl_idname = "surfcore.skin"
    bl_label = "Skin"

    multiple: bpy.props.BoolProperty(name="Multiple surfaces", default=False, options={'SKIP_SAVE'},
                                     description="More than two curves: one ruled surface between each pair of neighbouring curves (Surfcore's own); "
                                                 "off: one smooth surface through all of them, as Alias")
    structure: EnumProperty(name="Surface Structure", items=[
        ("OPEN", "Open", "From the first curve to the last (Alias' default)"),
        ("CLOSED", "Closed", "Also from the last curve back to the first (three or more curves)")], default="OPEN")
    crown_mode: EnumProperty(name="Crown Mode", items=CROWN_MODES, default="OFF")
    crown_proportional: FloatProperty(name="Crown Height", default=0.0, min=-1.0, max=1.0, precision=3,
                                      description="Proportional: the crown height as a fraction of the width "
                                                  "(Alias' default 0)")
    crown_absolute: FloatProperty(name="Crown Height", default=0.0, unit='LENGTH',
                                  description="Absolute: the crown height (Alias' default 0)")
    crown_flip: bpy.props.BoolProperty(name="Crown Flip", default=False, description="The crown on the other side")
    crown_shape: FloatProperty(name="Crown Shape", default=1.0, min=0.05, max=20.0,
                               description="1: one centre CV row (degree 2, Alias' default); otherwise degree 3 with "
                                           "two centre rows at Shape / 3 of the width from each edge (both in the middle from 1.5; Alias)")
    crown_position: FloatProperty(name="Crown Position", default=0.0, min=-1.0, max=1.0,
                                  description="Moves the crown from the middle (0, Alias' default) toward either edge "
                                              "(-1 .. 1: the middle at (1 + Position) / 2 of the width; Alias)")

    explicit_control: bpy.props.BoolProperty(name="Explicit Control", default=False,
                                             description="Set the degree and spans of the result (Alias: off)")
    deg_u: IntProperty(name="U Degree", default=3, min=1, max=7, description="Degree along the curves (Alias: 3)")
    deg_v: IntProperty(name="V Degree", default=3, min=1, max=7, description="Degree from curve to curve (Alias: 3)")
    explicit_spans: bpy.props.BoolProperty(name="Explicit", default=True,
                                           description="Set the U spans (Alias' default); off: the curves' own spans, up to Max U Spans")
    spans_u: IntProperty(name="U Spans", default=1, min=1, max=100, description="Spans along the curves (Alias: 1)")
    max_spans_u: IntProperty(name="Max U Spans", default=100, min=1, max=100,
                             description="Most spans along the curves (Alias: 100)")
    spans_v: IntProperty(name="V Spans", default=1, min=1, max=100, description="Spans from curve to curve (Alias: 1)")
    flow_start: EnumProperty(name="Start", items=SKIN_FLOW, default="CONNECT", description="Where the surface starts on the two curves")
    flow_end: EnumProperty(name="End", items=SKIN_FLOW, default="CONNECT", description="Where the surface ends on the two curves")
    modify_range: bpy.props.BoolProperty(name="Modify Range", default=False,
                                         description="Use only a part of each of the two curves")
    range_1: FloatVectorProperty(name="Curve 1", size=2, default=(0.0, 1.0), min=0.0, max=1.0,
                                 description="Start and end on the first curve, as fractions of its parameter range")
    range_2: FloatVectorProperty(name="Curve 2", size=2, default=(0.0, 1.0), min=0.0, max=1.0,
                                 description="Start and end on the second curve, as fractions of its parameter range")
    chain_select: bpy.props.BoolProperty(name="Chain Select", default=False,
                                         description="A set of tangent (G1) continuous curves is one input: picking one takes the curves "
                                                     "that go on into it; one surface between any two joints (Alias: off)")
    chain_rule: bpy.props.StringProperty(default="ALIAS2027", options={'HIDDEN', 'SKIP_SAVE'})     # ("": one surface along the whole chain, before v0.485)
    section_rule: bpy.props.StringProperty(default="ALIAS2027", options={'HIDDEN', 'SKIP_SAVE'})   # ("": through three or more curves as before v0.489)
    sc_next: bpy.props.BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'})        # waiting for the next two curves
    META_KEEP = ("chain_rule", "section_rule", "multiple")
    bezier: bpy.props.BoolProperty(name="Bezier surfaces", default=False,
                                   description="One surface with a single span for every span (Alias: off)")

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "multiple")
        lay.prop(self, "bezier")
        lay.prop(self, "structure")
        lay.prop(self, "chain_select")
        lay.prop(self, "flow_start")
        lay.prop(self, "flow_end")
        lay.prop(self, "modify_range")
        if self.modify_range:
            lay.prop(self, "range_1")
            lay.prop(self, "range_2")
        lay.prop(self, "explicit_control")
        if self.explicit_control:
            for p in ("deg_u", "deg_v", "explicit_spans", "spans_u" if self.explicit_spans else "max_spans_u", "spans_v"):
                lay.prop(self, p)
        draw_crown(self, lay)

    def sc_pairs(self):
        """While the tool waits: does the second click build at once (Alias)? With Multiple surfaces or Closed any number is picked, then Enter."""
        return not self.multiple and self.structure == "OPEN"

    def _bezier(self):
        """(Runs before v0.489 took Bezier surfaces only with Multiple surfaces.)"""
        return self.bezier and bool(self.multiple or self.section_rule)

    def _options(self, count):
        """The options beyond curves and crown for the history (none: the spec as before)."""
        ext = {}
        if count > 2 and not self.multiple and self.section_rule:
            ext["sections"] = self.section_rule
        if self.explicit_control:
            ext["explicit"] = {"deg_u": self.deg_u, "deg_v": self.deg_v, "spans_v": self.spans_v,
                               **({"spans_u": self.spans_u} if self.explicit_spans else {"max_spans": self.max_spans_u})}
        pairs = count == 2 or self.multiple
        if pairs and (self.flow_start, self.flow_end) != ("CONNECT", "CONNECT"):
            ext["flow"] = [self.flow_start, self.flow_end]
        if self.modify_range:
            if count == 2:
                ext["range"] = [[round(x, 6) for x in r] for r in (self.range_1, self.range_2)]
            else:
                self.report({'INFO'}, "Skin: Modify Range needs two curves")
        if self.explicit_control or self.crown_mode != "OFF":
            ext["rule"] = "ALIAS2027"           # (without it, histories from before 2026-12-26: their own crown side and even spans)
        return ext

    def execute(self, context):
        curves = _input_curves(context)
        from .edges import picked
        if picked(context.scene):
            return self._with_edges(context)
        if len(curves) < 2:
            self.report({'INFO'}, "Pick two or more curves or surface edges (in order)")
            return {'CANCELLED'}
        if not self._some_length([["C", o.name] for o in curves]):
            return {'CANCELLED'}
        names = [o.name for o in curves]
        if self.chain_select:
            return self._chains(context, names)
        closed = self.structure == "CLOSED" and len(curves) >= 3
        if closed and not self.multiple:            # one periodic surface through all curves (Alias help)
            return self.run(context, lambda g: {"tool": "SKIN", "curves": names, "closed": True}, "skin", [curves])
        cr = crown_spec(self)
        ext = {**({"crown": cr} if cr else {}), **self._options(len(curves))}
        if self._bezier():
            pairs = list(zip(names, names[1:])) + ([(names[-1], names[0])] if closed else []) if self.multiple else [names]
            return self._run_specs(context, [{"tool": "SKIN", "curves": list(p), **ext} for p in pairs], curves[0])
        if not self.multiple or len(curves) < 3:
            if cr and len(curves) > 2:
                self.report({'INFO'}, "Skin: the crown is built on ruled skins (Multiple surfaces)")
            return self.run(context, lambda g: {"tool": "SKIN", "curves": names, **ext}, "skin", [curves])
        # Alias: one surface between each pair of neighbouring curves, ruled across (degree 1)
        pairs = [[curves[k], curves[k + 1]] for k in range(len(curves) - 1)]
        if closed:
            pairs.append([curves[-1], curves[0]])
        return self.run(context, lambda g: {"tool": "SKIN", "curves": [o.name for o in g], **ext}, "skin", pairs)

    def _chains(self, context, names):
        """Chain Select: each picked curve with the visible curves that go on into it tangentially is one input (Alias help)."""
        from . import is_curve, sc
        from .surfopts import skin_chains
        pool = {o.name: o for o in context.visible_objects if is_curve(o) and not o.get("sc_display")}
        world = {}
        for n, o in pool.items():
            try:
                world[n] = curve_world(o)
            except ValueError:                  # (a Blender curve of several pieces is no member)
                pass
        chains = skin_chains(sc, [n for n in names if n in world], world)
        if len(chains) < 2:
            self.report({'INFO'}, "Skin: Chain Select needs two or more chains of curves (pick a curve of each)")
            return {'CANCELLED'}
        closed = self.structure == "CLOSED" and len(chains) >= 3
        cr = crown_spec(self)
        ext = {**({"crown": cr} if cr else {}), **self._options(len(chains))}
        groups = [chains]
        if closed and not self.multiple:
            ext["closed"] = True
        elif self.multiple and len(chains) > 2:
            groups = [list(p) for p in zip(chains, chains[1:])] + ([[chains[-1], chains[0]]] if closed else [])
        specs = [{"tool": "SKIN", "curves": [n for ch in g for n, _r in ch], "chains": g, **ext} for g in groups]
        if self.chain_rule and not {"flow", "range", "closed"} & set(ext):
            out = []
            for s in specs:                     # (Alias: a surface between any two joints of the two chains)
                n = 0
                if len(s["chains"]) == 2 and max(map(len, s["chains"])) > 1:
                    from .curveedit import _reverse_curve
                    from .surfopts import skin_chain_parts
                    ch = [run if not next(r for n_, r in run if n_ in names) else [[n_, not r] for n_, r in reversed(run)] for run in s["chains"]]
                    try:
                        n = len(skin_chain_parts(sc, *[[_reverse_curve(world[n_]) if r else world[n_] for n_, r in run] for run in ch]))
                    except ValueError:          # (joints out of order: one surface as before)
                        pass
                out += [{**s, "chains": ch, "piece": i} for i in range(n)] or [s]
            specs = out
        return self._run_specs(context, specs, pool[chains[0][0][0]])

    def _run_specs(self, context, specs, ob):
        """One surface per history; with Bezier surfaces one per span."""
        if self._bezier() and not any(s.get("closed") for s in specs):
            from . import sc
            out = []
            for s in specs:
                try:
                    n = len(sc.surface_to_bezier(_compute(s)[0]))
                except ValueError as e:
                    self.report({'WARNING'}, f"Skin: {e}")
                    continue
                out += [{**s, "bezier": k} for k in range(n)]
            specs = out
        return self.run(context, lambda g: g[1], "skin", [[ob, s] for s in specs])

    def _some_length(self, inputs):
        """Told when two neighbouring inputs have no length (sides of surfaces closed to a point): there is no surface between two points."""
        from .pointedge import name_of, points_in
        bad = points_in(inputs)
        n = len(inputs)
        two = next(((i, k) for i in bad for k in ((i + 1) % n if self.structure == "CLOSED" else i + 1,) if k != i and k in bad), None)
        if two:
            self.report({'WARNING'}, f"Skin: {name_of(inputs[two[0]])} and {name_of(inputs[two[1]])} have no length")
        return two is None

    def _with_edges(self, context):
        """Surface edges (Pick > Edge) among the inputs, in pick order with the curves."""
        inputs = picked_inputs(context)
        if len(inputs) < 2:
            self.report({'INFO'}, "Pick two or more curves or surface edges (in order)")
            return {'CANCELLED'}
        if not self._some_length(inputs):
            return {'CANCELLED'}
        closed = self.structure == "CLOSED" and len(inputs) >= 3
        if closed and not self.multiple:            # one periodic surface through all inputs (Alias help)
            return self._run_specs(context, [{"tool": "SKIN", "inputs": inputs, "curves": [it[1] for it in inputs if it[0] == "C"],
                                              "surfaces": sorted({it[1] for it in inputs if it[0] == "E"}), "closed": True}],
                                   _first_input_object(inputs))
        cr = crown_spec(self)
        ext = {**({"crown": cr} if cr else {}), **self._options(len(inputs))}
        groups = [inputs]
        if self.multiple and len(inputs) > 2:
            groups = [list(p) for p in zip(inputs, inputs[1:])] + ([[inputs[-1], inputs[0]]] if closed else [])
        specs = [{"tool": "SKIN", "inputs": g, "curves": [it[1] for it in g if it[0] == "C"],
                  "surfaces": sorted({it[1] for it in g if it[0] == "E"}), **ext} for g in groups]
        return self._run_specs(context, specs, _first_input_object(inputs))


REBUILD_TIP = ("Rebuild this input before the surface is made: fewer spans within the position tolerance, no multi-knots, weights 1 "
               "(Alias: off)")


class SURFCORE_OT_square(_CurveTool, bpy.types.Operator):
    """Square: the surface bounded by four picked curves or surface edges that meet at their ends"""
    bl_idname = "surfcore.square"
    bl_label = "Square"

    min_degree: IntProperty(name="Degree", default=3, min=1, max=9, description="Surface degree (Alias: 3)")
    cont_b1: EnumProperty(name="Boundary 1", items=BOUND_ITEMS, default="G0",
                          description="Continuity to the surface whose edge the first boundary is (Pick > Edge)")
    cont_b2: EnumProperty(name="Boundary 2", items=BOUND_ITEMS, default="G0",
                          description="Continuity to the surface whose edge the second boundary is")
    cont_b3: EnumProperty(name="Boundary 3", items=BOUND_ITEMS, default="G0",
                          description="Continuity to the surface whose edge the third boundary is")
    cont_b4: EnumProperty(name="Boundary 4", items=BOUND_ITEMS, default="G0",
                          description="Continuity to the surface whose edge the fourth boundary is")
    blend_type: EnumProperty(name="Blend Type", default="LINEAR", items=[
        ("LINEAR", "Linear", "The interior from the boundary curves only"),
        ("CUBIC", "Cubic", "The interior also leaves each boundary with a continuity along the surface it meets "
                           "(the same as Linear where every boundary is G0)")])
    blend_13: FloatProperty(name="1-3 Boundary Blend", default=0.5, min=SQUARE_BLEND_RANGE[0],
                            max=SQUARE_BLEND_RANGE[1],
                            description="Point of equal influence of boundaries 1 and 3, from boundary 1 (0.5: the "
                                        "middle)")
    blend_24: FloatProperty(name="2-4 Boundary Blend", default=0.5, min=SQUARE_BLEND_RANGE[0],
                            max=SQUARE_BLEND_RANGE[1],
                            description="Point of equal influence of boundaries 2 and 4, from boundary 2")
    influence_13: FloatProperty(name="1-3 Influence", default=1.0, min=0.0, max=2.0,
                                description="How much boundaries 1 and 3 shape the surface (Cubic; at 0 it "
                                            "blends mostly between 2 and 4)")
    influence_24: FloatProperty(name="2-4 Influence", default=1.0, min=0.0, max=2.0,
                                description="How much boundaries 2 and 4 shape the surface (Cubic; at 0 it "
                                            "blends mostly between 1 and 3)")
    max_new_spans: IntProperty(name="Max. New Spans", default=10, min=0, max=50,
                               description="Most spans inserted on each edge to reach its continuity (Alias "
                                           "Continuity Options; knots go into the middle of the worst span)")
    insert_mid: bpy.props.BoolProperty(name="Insert at Midpoint", default=True,
                                       description="New spans go into the middle of the span with the largest deviation; off: "
                                                   "where the deviation is largest (Alias: on)")
    colinear_b1: bpy.props.BoolProperty(name="Colinear 1", default=False, description=COLINEAR_TIP)
    colinear_b2: bpy.props.BoolProperty(name="Colinear 2", default=False, description=COLINEAR_TIP)
    colinear_b3: bpy.props.BoolProperty(name="Colinear 3", default=False, description=COLINEAR_TIP)
    colinear_b4: bpy.props.BoolProperty(name="Colinear 4", default=False, description=COLINEAR_TIP)
    rebuild_b1: bpy.props.BoolProperty(name="Rebuild 1", default=False, description=REBUILD_TIP)
    rebuild_b2: bpy.props.BoolProperty(name="Rebuild 2", default=False, description=REBUILD_TIP)
    rebuild_b3: bpy.props.BoolProperty(name="Rebuild 3", default=False, description=REBUILD_TIP)
    rebuild_b4: bpy.props.BoolProperty(name="Rebuild 4", default=False, description=REBUILD_TIP)
    explicit_control: bpy.props.BoolProperty(name="Explicit Control", default=False,
                                             description="Set the degree and spans of the result (Alias option; "
                                                         "no spans are then added for continuity)")
    deg_u: IntProperty(name="U Degree", default=3, min=1, max=9, description="Degree along boundary 1 (Alias: 3)")
    deg_v: IntProperty(name="V Degree", default=3, min=1, max=9, description="Degree across (Alias: 3)")
    spans_u: IntProperty(name="U Spans", default=1, min=1, max=100, description="Spans along boundary 1 (Alias: 1)")
    spans_v: IntProperty(name="V Spans", default=1, min=1, max=100, description="Spans across (Alias: 1)")

    def draw(self, context):
        lay = self.layout
        for p in ("min_degree",) + SQUARE_BOUNDS + ("blend_type", "blend_13", "blend_24"):
            lay.prop(self, p)
        row = lay.row(align=True)
        for i in range(1, 5):
            row.prop(self, f"rebuild_b{i}", toggle=True)
        if self.blend_type == "CUBIC":
            lay.prop(self, "influence_13")
            lay.prop(self, "influence_24")
        if not self.explicit_control:
            lay.prop(self, "max_new_spans")
            lay.prop(self, "insert_mid")
            if any(getattr(self, b) in ("G1", "G2") for b in SQUARE_BOUNDS):     # Alias: Colinear Options, for G1 / G2 boundaries
                row = lay.row(align=True)
                for i, b in enumerate(SQUARE_BOUNDS):
                    sub = row.row(align=True)
                    sub.active = getattr(self, b) in ("G1", "G2")
                    sub.prop(self, f"colinear_b{i + 1}", toggle=True)
        lay.prop(self, "explicit_control")
        if self.explicit_control:
            for p in ("deg_u", "spans_u", "deg_v", "spans_v"):
                lay.prop(self, p)

    def execute(self, context):
        from .edges import edge_key, picked
        items = [(o.name, ["C", o.name]) for o in _input_curves(context)]
        items += [(edge_key(e), ["E", e[0], e[1]]) for e in picked(context.scene)]
        order = {n: i for i, n in enumerate(_pick_order)}
        items.sort(key=lambda it: order.get(it[0], -1))
        inputs = [it[1] for it in items]
        if len(inputs) != 4:
            self.report({'INFO'}, "Pick exactly four boundary curves (or surface edges with Pick > Edge)")
            return {'CANCELLED'}
        if all(it[0] == "C" for it in inputs):          # plain curves: the spec as before (v0.265.0)
            spec = {"tool": "SQUARE", "curves": [it[1] for it in inputs], "min_degree": self.min_degree}
        else:
            neighbours = {str(k): [it[1], it[2]] for k, it in enumerate(inputs) if it[0] == "E"}
            spec = {"tool": "SQUARE", "inputs": inputs, "curves": [it[1] for it in inputs if it[0] == "C"],
                    "surfaces": sorted({n[0] for n in neighbours.values()}), "neighbours": neighbours,
                    "min_degree": self.min_degree}
        spec["corners"] = "NEAREST"
        spec["rule"] = "ALIAS2027"                  # older specs (no key): surftools.square_blend and square_continuity
        if any(getattr(self, key) == "G2" for key in SQUARE_BOUNDS):
            spec["rule_g2"] = "ALIAS2027B"          # (without it: Surfcore's own construction for G2)
        for key in SQUARE_BOUNDS:
            if getattr(self, key) != "G0":
                spec[key] = getattr(self, key)
        if self.max_new_spans != 10:
            spec["max_new_spans"] = self.max_new_spans
        if not self.insert_mid:
            spec["insert_mid"] = False
        rebuild = [i for i in range(4) if getattr(self, f"rebuild_b{i + 1}")]
        if rebuild:
            spec["rebuild"] = rebuild
        off = [b for i, b in enumerate(SQUARE_BOUNDS) if not getattr(self, f"colinear_b{i + 1}")
               and getattr(self, b) in ("G1", "G2") and not self.explicit_control]
        if off:                                     # (older specs: colinear on every boundary)
            spec["colinear_off"] = off
        spec["blend_type"] = self.blend_type        # older specs (no key) were built Linear
        if self.explicit_control:
            spec["explicit"] = {"deg_u": self.deg_u, "deg_v": self.deg_v, "spans_u": self.spans_u,
                                "spans_v": self.spans_v}
        for p in ("blend_13", "blend_24", "influence_13", "influence_24"):
            dflt = 0.5 if p.startswith("blend") else 1.0
            if abs(getattr(self, p) - dflt) > 1e-9:
                spec[p] = round(getattr(self, p), 6)
        return self.run(context, lambda g: spec, "square", [[_first_input_object(inputs)]])


class SURFCORE_OT_multi_blend(_CurveTool, bpy.types.Operator):
    """Multi Blend (Alias): the surfaces filling a hole bounded by three or more surface edges, tangent (G1) to
    the surfaces around it: patches around a star point, or with Single Surface one surface for four sides; pick
    the surfaces (the edges facing the hole are used) or their edges (Pick > Edge)"""
    bl_idname = "surfcore.multi_blend"
    bl_label = "Multi Blend"
    single_surface: bpy.props.BoolProperty(
        name="Single Surface", default=False,
        description="Four sides: one surface filling the hole; off (Alias' default, mo_multiblend_single_surface 0) "
                    "one patch per corner around a star point. Three sides always make three patches (Alias: a "
                    "triangular surface must be split into three rectangular ones)")
    degree: IntProperty(name="U Degree", default=3, min=3, max=9,
                        description="Single Surface: the least degree in U (Alias: 3). Sides with one span give degree 5 at "
                                    "least, as Alias")
    degree_v: IntProperty(name="V Degree", default=3, min=3, max=9, description="Single Surface: the least degree in V (Alias: 3)")
    tol: FloatProperty(name="G1 Tolerance", default=0.1, min=0.001, max=10.0,
                       description="Tangent angle (degrees) the sides must reach; spans are added until they do (Alias: 0.1)")
    max_spans: IntProperty(name="Max Spans", default=8, min=1, max=20)
    edge_continuity: EnumProperty(name="Edge Continuity", default="G1", items=[
        ("G1", "G1 Tangent", "Tangent to the four surfaces (Alias' default)"),
        ("G2", "G2 Curvature", "Also the curvature across each side matches the surface it meets (away from the "
                               "corners)")])
    seam_continuity: EnumProperty(name="Seam Continuity", default="G1", items=[
        ("G1", "G1 Tangent", "The patches are tangent to each other (degree 4, four sides 5; Alias' default)"),
        ("G2", "G2 Curvature", "Also the curvature runs on across the seams (degree 7 for three sides, else 6, as "
                               "Alias)")], description="Patches around a star point: how they meet each other")
    shape_factor: FloatProperty(name="Shape Factor", default=1.0, min=0.0, max=1.8,
                                description="Patches around a star point: scales the star point's height over the "
                                            "seams' starts; larger is fuller (Alias: 1)")
    inner_curvature: bpy.props.BoolProperty(
        name="Inner Curvature", default=False,
        description="Patches around a star point with G1 seams: the curvature across the seams evened out "
                    "(degree 5 as Alias)")
    cross_variation: bpy.props.BoolProperty(
        name="Cross Variation", default=False,
        description="Patches around a star point with G2 seams: the seams leave the sides as steeply as the "
                    "neighbouring sides do, which moves the star point: higher on three sides, lower on five or more "
                    "(Alias: off)")
    split_type: EnumProperty(name="Edge Split Type", default="PARAMETER", items=[
        ("PARAMETER", "Parameter", "The seams start in the middle of each side's parameter range (Alias' default)"),
        ("ARC_LENGTH", "Arc Length", "The seams start in the middle of each side's arc length"),
        ("FLEXURE", "Flexure", "The seams start where half of each side's bending is reached (arc length weighted by "
                               "the root of the curvature, as Alias)"),
        ("USER", "User Defined", "The seams start where Split At puts them on each side (Alias drags a handle on "
                                 "each edge)")],
        description="Patches around a star point: where the seams to the star point start (Alias' pref "
                    "mo_multiblend_split_type)")
    split_at: bpy.props.FloatVectorProperty(
        name="Split At", size=8, default=(0.5,) * 8, min=0.05, max=0.95,
        description="Edge Split Type User Defined: where the seam starts on each side, as a fraction of its arc "
                    "length from the side's start (sides in the order picked)")
    star_point: EnumProperty(name="Star Point", default="AUTOMATIC", items=[
        ("AUTOMATIC", "Automatic", "The star point as solved (Alias' default)"),
        ("PLANAR", "Planar", "The solved star point moved within its tangent plane (Star Shift A along the "
                             "direction to the first side's middle, B square to it); its normal kept"),
        ("NORMAL", "Normal", "The solved star point moved along its normal by Star Height"),
        ("VIEW", "View", "The solved star point moved in the view plane (Star Shift A along the view's horizontal, "
                         "B its vertical)")],
        description="3 or 5+ sides: Alias' Star Point Modification")
    sc_view: bpy.props.FloatVectorProperty(size=3, default=(0.0, 0.0, 0.0), options={'HIDDEN', 'SKIP_SAVE'})
    star_shift_a: FloatProperty(name="Star Shift A", default=0.0, unit='LENGTH',
                                description="Star Point Planar: toward the first side's middle (Alias drags the "
                                            "circle manipulator)")
    star_shift_b: FloatProperty(name="Star Shift B", default=0.0, unit='LENGTH',
                                description="Star Point Planar: square to that, within the tangent plane")
    star_height: FloatProperty(name="Star Height", default=0.0, unit='LENGTH',
                               description="Star Point Normal: how far the star point moves along its normal "
                                           "(toward the side the surrounding surfaces face; Alias drags it)")
    chain_select: bpy.props.BoolProperty(
        name="Chain Select", default=True,
        description="Edges that run on into each other (tangent) are one side of the hole (Alias' pref "
                    "mo_multiblend_chain_select: on)")
    create_history: bpy.props.BoolProperty(
        name="Create History", default=True, description="The surfaces follow the ones around the hole (Alias: on)")
    sc_sides: IntProperty(default=4, options={'HIDDEN', 'SKIP_SAVE'})
    # "" from Query Edit on a run of before Edge Continuity G2 worked with two sides: it stays as it was (history.py)
    two_rule: bpy.props.StringProperty(default="G2", options={'HIDDEN', 'SKIP_SAVE'})
    META_KEEP = ("two_rule",)

    def draw(self, context):
        col = self.layout.column()
        if self.sc_sides == 4:
            col.prop(self, "single_surface")
        if self.sc_sides == 4 and self.single_surface:
            col.prop(self, "degree")
            col.prop(self, "degree_v")
            col.prop(self, "tol")
            col.prop(self, "max_spans")
            col.prop(self, "edge_continuity")
        elif self.sc_sides == 2:
            col.label(text=f"2 sides: four patches between two star points, degree {4 if self.edge_continuity == 'G2' and self.two_rule else 3}")
            col.prop(self, "edge_continuity")
            col.prop(self, "chain_select")
        else:
            from .multiblend_n import plain_degree
            deg = ((7 if self.sc_sides == 3 else 6) if self.seam_continuity == "G2" else 5 if self.inner_curvature
                   else plain_degree(self.sc_sides))
            col.label(text=f"{self.sc_sides} sides: patches around a star point, degree {deg}")
            col.prop(self, "split_type")
            if self.split_type == "USER":
                for q in range(min(self.sc_sides, 8)):
                    col.prop(self, "split_at", index=q, text=f"Split At, side {q + 1}")
            col.prop(self, "edge_continuity")
            col.prop(self, "seam_continuity")
            col.prop(self, "shape_factor")
            if self.seam_continuity == "G1":
                col.prop(self, "inner_curvature")
            else:
                col.prop(self, "cross_variation")
            col.prop(self, "star_point")
            if self.star_point == "NORMAL":
                col.prop(self, "star_height")
            elif self.star_point in ("PLANAR", "VIEW"):
                col.prop(self, "star_shift_a")
                col.prop(self, "star_shift_b")
            col.prop(self, "chain_select")
        col.prop(self, "create_history")

    def execute(self, context):
        from . import sc
        from .edges import picked
        from .multiblend_n import corner_gap, narrow_for, sides_of
        from .surfedit import COS_KEY
        from .units import mm_per_unit
        edges = [e for e in picked(context.scene) if e[0] in bpy.data.objects]
        crvs = _input_curves(context)                        # (curves on surface: the hole may be a trimmed one)
        if len(edges) + len(crvs) >= 2:
            obs = [bpy.data.objects[n] for n, _e in edges]
            eds = [e for _n, e in edges]
        elif edges or crvs:
            self.report({'INFO'}, f"Multi Blend: {len(edges) + len(crvs)} edge(s) picked; the hole needs 2 or more")
            return {'CANCELLED'}
        else:
            obs = _input_surfaces(context)
            if len(obs) < 3:
                self.report({'INFO'}, "Multi Blend: pick the surfaces around the hole (3 or more), or their edges (2 or more)")
                return {'CANCELLED'}
            eds = _hole_edges(obs)
        surfs, items = list(obs), [["E", i, e] for i, e in enumerate(eds)]
        for i, c in enumerate(crvs):
            on = object_named(json.loads(c[COS_KEY]).get("surface", "")) if COS_KEY in c else None
            if on is not None and on not in surfs:
                surfs.append(on)
            items.append(["C", i, surfs.index(on) if on is not None else -1])
        try:
            from .trimedge import with_ribbons
            given = with_ribbons(items, [curve_world(c) for c in crvs], [o.name for o in surfs])
            narrow = narrow_for(sides_of(sc, *given, self.chain_select))
            sides = sides_of(sc, *given, self.chain_select, narrow)
            gap, short = corner_gap(sides)
            if gap > 0.1 * short:
                raise ValueError(f"the edges do not go round a hole (a gap of {gap * mm_per_unit():.4g} mm between two "
                                 f"of them)")
        except ValueError as e:
            self.report({'WARNING'}, f"Multi Blend: {e}")
            return {'CANCELLED'}
        self.sc_sides = len(sides)
        base = {"curves": [o.name for o in crvs], "surfaces": [o.name for o in surfs], "items": items,
                "chain": self.chain_select, "narrow": narrow}
        if self.sc_sides != 4 or not self.single_surface:
            return self._patches(context, surfs, crvs, sides, base, gap)
        r = self.run(context, lambda g: {"tool": "MULTIBLEND", **base, "degree": self.degree, "degree_v": self.degree_v, "tol": self.tol,
                                         "max_spans": self.max_spans,
                                         **({"continuity": "G2"} if self.edge_continuity == "G2" else {})},
                     "multiblend", [surfs or crvs])
        if 'FINISHED' in r and filletcheck.turns_back(surface_world(context.view_layer.objects.active.name)):
            self.report({'WARNING'}, "Multi Blend: built, but the surface folds")
        if not self.create_history and 'FINISHED' in r:
            del context.view_layer.objects.active[BUILD_KEY]
        return r


def _multi_blend_patches(self, context, surfs, crvs, sides, base, gap):
    """Patches around a star point, one per corner of the hole (multiblend_n). sides: multiblend_n.sides_of(base)."""
    from . import create_cage, rebuild_display, remember_selection, sc
    from .multiblend_n import border_gap, patches_of
    from .units import mm_per_unit
    h = self.star_height if self.star_point == "NORMAL" else 0.0
    sh = [self.star_shift_a, self.star_shift_b] if self.star_point in ("PLANAR", "VIEW") else [0.0, 0.0]
    at = [float(x) for x in self.split_at[:len(sides)]] if self.split_type == "USER" else None
    vd = None
    if self.star_point == "VIEW":
        from .curveedit import view_axis
        vd = [float(x) for x in view_axis(self, context)]
    mm = mm_per_unit()
    try:
        sg, eg = self.seam_continuity == "G2", self.edge_continuity == "G2"
        two = eg and len(sides) == 2 and bool(self.two_rule)
        eg = eg and len(sides) != 2
        ig = self.inner_curvature and not sg
        cv = self.cross_variation and sg
        patches, _star = patches_of(sc, sides, split=self.split_type, star_height=h, star_shift=tuple(sh), star_view=vd,
                                    split_at=at, seam_g2=sg, edge_g2=eg, inner_g2=ig, shape_factor=self.shape_factor,
                                    cross_variation=cv, tol=0.1 / mm, two_g2=two)          # mo_multiblend_tolG0: 0.1 mm
        off = border_gap(sc, sides, patches)
    except (ValueError, np.linalg.LinAlgError) as e:
        self.report({'WARNING'}, f"Multi Blend: {e}")
        return {'CANCELLED'}
    made = []
    for k, P in enumerate(patches):
        ob = create_cage(f"multiblend {k}", P, list((surfs or crvs)[0].users_collection))
        rebuild_display(ob)
        if self.create_history:                              # each patch follows the surfaces and curves
            ob[BUILD_KEY] = json.dumps({"tool": "MULTIBLEND3", **base, "gap": 0.1 / mm,
                                        "piece": k, "split": self.split_type, "star_height": h,
                                        **({"star_shift": sh} if any(sh) else {}),
                                        **({"star_view": vd} if vd is not None and any(sh) else {}),
                                        **({"split_at": at} if at is not None else {}),
                                        **({"seam_g2": True} if sg else {}), **({"edge_g2": True} if eg else {}),
                                        **({"two_g2": True} if two else {}),
                                        **({"inner_g2": True} if ig else {}),
                                        **({"cross_variation": True} if cv else {}),
                                        **({"shape": self.shape_factor} if self.shape_factor != 1.0 else {})})
        made.append(ob)
    for o in context.selected_objects:
        o.select_set(False)
    for o in made:
        o.select_set(True)
    context.view_layer.objects.active = made[0]
    remember_selection(context.view_layer)
    msg = f"Multi Blend: {len(made)} surfaces around a star point (degree {patches[0][0]})"
    if len(sides) == 2:
        from .multiblend_two import rim_angle
        msg = (f"Multi Blend: {len(made)} surfaces between two star points (degree {patches[0][0]}), tangent to the surroundings "
               f"within {rim_angle(sc, sides, patches):.2g} degrees")
    bad = [f"{ob.name} folds" for ob, P in zip(made, patches) if filletcheck.turns_back(P)]
    if off * mm > 0.1:
        bad.append(f"their borders leave the edges by up to {off * mm:.3g} mm")
    if gap * mm > 0.1:
        bad.append(f"the edges do not meet at a corner ({gap * mm:.3g} mm)")
    self.report({'WARNING'} if bad else {'INFO'}, "; ".join([msg] + bad))
    return {'FINISHED'}


SURFCORE_OT_multi_blend._patches = _multi_blend_patches


def _hole_edges(obs):
    """For each of the surfaces around a hole the natural edge facing it: the edge nearest the middle
    of all the surfaces."""
    from .edges import EDGES, edge_points
    Ss = [surface_world(o.name) for o in obs]
    mids = [np.mean(np.array(S[6], dtype=np.float64), axis=0) for S in Ss]
    centre = np.mean(mids, axis=0)
    out = []
    for S in Ss:
        out.append(min(EDGES, key=lambda e: float(np.linalg.norm(np.mean(edge_points(S, e, 9), axis=0) - centre))))
    return out


def _input_surfaces(context):
    from . import is_surface
    sel = [o for o in context.selected_objects if is_surface(o)]
    order = {n: i for i, n in enumerate(_pick_order)}
    return sorted(sel, key=lambda o: order.get(o.name, -1))


class SURFCORE_OT_profile(_CurveTool, bpy.types.Operator):
    """Profile: the profile curve(s) swept along a chain of path curves, one surface per profile and
    path curve (pick the profile curves first, then the path curves)"""
    bl_idname = "surfcore.profile"
    bl_label = "Profile"

    profiles: IntProperty(name="Profile curves", default=1, min=1, max=32,
                          description="How many of the picked curves (the first ones) form the profile; the rest is the path")
    profile_sets: IntProperty(name="Profile Sets", default=1, min=1, max=32,
                              description="Several profiles along the rail (Alias: Accept after each profile set): "
                                          "the first this many picked curves are separate profiles, one surface "
                                          "through all, blended by Transition; the rest is the path")
    transition: EnumProperty(name="Transition", default="GLOBAL", items=[
        ("GLOBAL", "Global", "A smooth shape through all profiles (can undulate)"),
        ("LOCAL", "Local", "Smooth around each profile (from its neighbours)"),
        ("LIMITED", "Limited", "Smooth, kept within the neighbouring profiles' range (no overshoot)"),
        ("LINEAR", "Linear", "Straight between neighbouring profiles")],
        description="How several profile sets blend along the rail (Alias' Transition type; pref "
                    "mo_profile_transition_type 1)")
    orientation: EnumProperty(name="Profile Orientation", default="NATURAL", items=[
        ("NATURAL", "Natural", "The frame set only by Frame Travel (Alias 2027's default)"),
        ("SURFACE_NORMAL", "Surface Normal", "The frame follows the normal of the picked surface at the path's "
                                             "closest point (pick the surface too)"),
        ("GUIDE", "Guide Curve", "The frame turns toward a guide curve (pick it last): the direction to where it "
                                 "crosses the path's normal plane"),
        ("RAIL2", "2nd Rail", "The profile is carried between the path and a second rail (pick it last), turned and "
                              "scaled to keep its place between them, as Rail Surface with two rails"),
        ("TARGET", "Rotate to Target", "The profile turns about the path until it touches the target (pick it last: "
                                       "a surface or a curve, see Profile target)"),
        ("SLIDE", "Slide to Target", "The profile slides along a surface until it touches the target, its frame "
                                     "tangent to that surface (pick the profile(s), the path, the surface it slides "
                                     "on, then the target)")])
    profile_target: EnumProperty(name="Profile target", default="SURFACE", items=[
        ("SURFACE", "Surface", "The target is a surface (Slide to Target: picked after the sliding surface)"),
        ("CURVE", "Curve", "The target is a curve (picked last)")],
        description="Rotate / Slide to Target: what the profile turns or slides to (Alias' pref mo_profile_target "
                    "1: Surface)")
    use_profile_point: bpy.props.BoolProperty(name="Use Profile Point", default=False,
                                              description="Rotate to Target: this point of the profile is the one "
                                                          "that touches the target (Alias' pref mo_profile_use_point: "
                                                          "off)")
    profile_point: FloatProperty(name="Profile Point", default=1.0, min=0.0, max=1.0,
                                 description="Use Profile Point: where on the profile, as a share of its parameter "
                                             "range (Alias picks it on the profile)")
    scaling: EnumProperty(name="Profile Scaling", default="NONE", items=[
        ("NONE", "No Scaling", "The profile keeps its size"),
        ("NONPROP", "Non-proportional", "Scaled in one direction: toward the guide curve / 2nd rail, by its distance "
                                        "against the start's"),
        ("PROP", "Proportional", "Scaled in both directions of the profile's plane by that ratio")],
        description="Guide Curve / 2nd Rail: the profile scaled with the distance to that curve (Alias' Profile "
                    "Scaling; pref mo_profile_scaling 0)")
    frame_travel: EnumProperty(name="Frame travel", default="RADIAL",
                               items=[("RADIAL", "Radial", "Alias' default: the profile turns with the path (rotation-minimizing frame)"),
                                      ("PARALLEL", "Parallel", "The profile keeps its orientation: translated along the path")],
                               description="Alias' Frame travel")
    explicit_control: bpy.props.BoolProperty(name="Explicit control", default=False,
                                             description="Choose the degrees and the most spans along the path "
                                                         "(Alias option)")
    u_degree: IntProperty(name="(Length) U degree", default=5, min=1, max=9, description="Degree along the path")
    v_degree: IntProperty(name="(Section) V degree", default=5, min=1, max=9, description="Degree of the profile")
    max_spans: IntProperty(name="Maximum spans", default=1, min=1, max=100,
                           description="Most spans along the path (Alias default 1)")
    rebuild: bpy.props.BoolProperty(name="Rebuild", default=False,
                                    description="Spans added along the path until the surface is within the position "
                                                "tolerance of the exact sweep (Alias option; Alias places its spans "
                                                "differently)")
    surface_type: EnumProperty(name="Surface type", default="MULTIPLE", items=[
        ("SINGLE", "Single surface", "One surface along the whole path: a chain's joints become single knots, so between them the edge "
                                     "leaves the path a little"),
        ("MULTIPLE", "Multiple surfaces", "One surface for each curve of the path (Alias' default)")],
        description="A path of several curves (Alias' Surface type)")
    chain_select: bpy.props.BoolProperty(name="Chain Select", default=True,      # (Alias' mo_profile_pick_chain: on)
                                         description="A set of tangent (G1) continuous curves is one input: picking one takes the curves "
                                                     "that go on into it, for the profile and for the path (Alias: on)")
    bezier: bpy.props.BoolProperty(name="Bezier surfaces", default=False,
                                   description="The surfaces cut at their knots: one span each (Alias option, off)")
    touch_line: EnumProperty(name="Touch line type", default="NONE", items=[
        ("NONE", "None", "No curve (Alias' default)"),
        ("CURVE", "Free Curve", "A free curve where the profile touches the target surface")],
        description="Rotate / Slide to Target with a surface target: a curve along the contact (Alias' pref "
                    "mo_profile_touch_line_type 0)")
    manips: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})      # the in-canvas manipulators
    modify_range: bpy.props.BoolProperty(name="Modify range", default=False,
                                         description="Sweep only part of the path (Alias option)")
    range_start: FloatProperty(name="Profile start", default=0.0, min=0.0, max=1.0,
                               description="Where the surface starts, as a fraction of the path's parameter range")
    range_end: FloatProperty(name="Profile end", default=1.0, min=0.0, max=1.0,
                             description="Where the surface ends, as a fraction of the path's parameter range")

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "profile_sets")
        if self.profile_sets > 1:
            lay.prop(self, "transition")
            lay.prop(self, "frame_travel")
            lay.prop(self, "rebuild")
            lay.prop(self, "chain_select")
            return
        for p in ("profiles", "orientation", "frame_travel", "transition", "explicit_control", "rebuild"):
            if p == "transition" and self.orientation != "NATURAL":    # it blends the manipulators
                continue
            lay.prop(self, p)
            if p == "orientation" and self.orientation == "SLIDE":
                lay.prop(self, "profile_target")
                lay.prop(self, "use_profile_point")
                if self.use_profile_point:
                    lay.prop(self, "profile_point")
            if p == "orientation" and self.orientation in ("GUIDE", "TARGET"):   # Alias: none for 2nd Rail
                if self.orientation == "TARGET":
                    lay.prop(self, "profile_target")
                if self.orientation == "GUIDE" or self.profile_target == "CURVE":
                    lay.prop(self, "scaling")
                if self.orientation == "TARGET":
                    lay.prop(self, "use_profile_point")
                    if self.use_profile_point:
                        lay.prop(self, "profile_point")
        if self.explicit_control:
            for p in ("u_degree", "v_degree", "max_spans"):
                lay.prop(self, p)
        if self.orientation != "RAIL2" and not self.explicit_control:
            lay.prop(self, "surface_type")
        lay.prop(self, "bezier")
        lay.prop(self, "chain_select")
        box = lay.box()
        box.label(text="Modify Range")
        box.prop(self, "modify_range")
        if self.modify_range:
            box.prop(self, "range_start")
            box.prop(self, "range_end")
        if self.orientation in ("TARGET", "SLIDE") and self.profile_target == "SURFACE":
            lay.prop(self, "touch_line")

    def _groups(self, ob, spec, ni, nj):
        """[object, profile piece, path piece] for every surface the spec gives."""
        if spec.get("range") or spec.get("bezier"):
            from . import sc
            try:
                ni, nj = _profile_piece(sc, [curve_world(bpy.data.objects[n]) for n in spec["curves"]], {**spec, "count": True},
                                        [surface_world(n) for n in spec.get("surfaces", ())])
            except ValueError:
                ni = nj = 1                     # run reports why
        elif spec.get("single"):
            nj = 1
        return [[ob, i, j] for i in range(ni) for j in range(nj)]

    def _touch(self, context, spec):
        """Touch line type Free Curve: the curve "touch", with history, picked along with the surfaces."""
        from .curveedit import new_curve
        made = [o for o in context.selected_objects]
        try:
            ob = new_curve(context, "touch", profile_touch_line(spec), object_named(spec["curves"][0]))
        except ValueError as e:
            self.report({'WARNING'}, f"Touch line: {e}")
            return
        ob[BUILD_KEY] = json.dumps({**spec, "tool": "PROFILETOUCH"})
        act = made[-1] if made else None
        for o in [*made, ob]:
            o.select_set(True)
        context.view_layer.objects.active = act or ob
        from . import sync_display_selection
        sync_display_selection(context.view_layer)

    def _chained(self, context, cs, nprof, tail):
        """Chain Select: the profile curves (the first nprof picks; 0: none chained) and the path curves (the picks after them but the
        last `tail`) with every visible curve tangent-continuous with them, each run in order (curveedit.chain_runs). Returns (curves,
        number of profile curves). Not compared with Alias beyond its record (PROFILE_2027.md, Chains 7: one click takes both)."""
        if not self._chain:
            return cs, nprof
        from .curveedit import chain_runs
        rest = cs[len(cs) - tail:] if tail else []
        prof = [x for run, _c in chain_runs(context, cs[:nprof]) for x, _r in run if x not in rest] if nprof else []
        path = []
        for run, _c in chain_runs(context, [o for o in cs[nprof:len(cs) - tail] if o not in prof]):
            path += [x for x, _r in run if x not in prof and x not in rest and x not in path]
        return [*(prof or cs[:nprof]), *path, *rest], len(prof) or nprof

    def execute(self, context):
        cs = _input_curves(context)
        from .chainrun import chain_on
        self._chain = chain_on(self)
        sc_ = context.scene
        reb = {}
        if self.rebuild:                        # the position tolerance (the setting is in scene units)
            reb = {"rebuild": max(float(getattr(sc_, "surfcore_tol_position", 1e-5)), 1e-9)}
        elif self.surface_type == "SINGLE" and self.orientation != "RAIL2" and not (self.explicit_control and self.profile_sets < 2):
            reb = {"single": True}
        if self.bezier:
            reb["bezier"] = True
        if self.profile_sets > 1:               # several profile sets: one surface along the rail (Natural)
            if len(cs) < self.profile_sets + 1:
                self.report({'INFO'}, f"Pick the {self.profile_sets} profile curves, then the path curve(s)")
                return {'CANCELLED'}
            cs = [*cs[:self.profile_sets], *self._chained(context, cs[self.profile_sets:], 0, 0)[0]]    # (the path only)
            spec = {"tool": "PROFILE", "rule": "ALIAS2027B", "curves": [o.name for o in cs], "profiles": 1, "sets": self.profile_sets,
                    "transition": self.transition, "frame": self.frame_travel, **reb}
            return self.run(context, lambda g: {**spec, "piece": [g[1], g[2]]}, "profile", self._groups(cs[0], spec, 1, 1))
        if self.orientation == "SLIDE":
            ss = _input_surfaces(context)
            on_curve = self.profile_target == "CURVE"
            if len(cs) < self.profiles + 1 + on_curve or len(ss) < 2 - on_curve:
                self.report({'INFO'}, "Slide to Target: pick the profile curve(s), the path curve(s), the surface to "
                            "slide on, then the target " + ("curve" if on_curve else "surface"))
                return {'CANCELLED'}
            cs, nprof = self._chained(context, cs, self.profiles, int(on_curve))
            names = [o.name for o in cs]
            npath = len(cs) - nprof - on_curve
            extra = {"orientation": "SLIDE", "target_kind": self.profile_target,
                     "surfaces": [o.name for o in ss[:2 - on_curve]]}
            if self.use_profile_point:
                extra["profile_point"] = self.profile_point
            spec = {**extra, "tool": "PROFILE", "rule": "ALIAS2027B", "curves": names, "profiles": nprof,
                    "frame": self.frame_travel, **reb}
            res = self.run(context, lambda g: {**spec, "piece": [g[1], g[2]]}, "profile", self._groups(cs[0], spec, nprof, npath))
            if res == {'FINISHED'} and not on_curve and self.touch_line == "CURVE":
                self._touch(context, spec)
            return res
        to_srf = self.orientation == "TARGET" and self.profile_target == "SURFACE"
        guided = self.orientation in ("GUIDE", "RAIL2", "TARGET") and not to_srf
        if len(cs) < self.profiles + 1 + guided:
            self.report({'INFO'}, "Pick the profile curve(s), then the path curve(s)"
                        + (", then the guide curve / 2nd rail" if guided else ""))
            return {'CANCELLED'}
        cs, nprof = self._chained(context, cs, self.profiles, int(guided))
        names = [o.name for o in cs]
        npath = len(cs) - nprof - guided
        ex = {}
        if self.explicit_control:
            sc_ = context.scene
            tol = max(float(getattr(sc_, "surfcore_tol_position", 1e-5)), 1e-9)
            ex = {"explicit": {"u_degree": self.u_degree, "v_degree": self.v_degree, "max_spans": self.max_spans,
                               "tol": tol}}
        rng = self.modify_range and self.orientation == "NATURAL" \
            and (self.range_start > 1e-9 or self.range_end < 1.0 - 1e-9)
        if rng:
            ex = {**ex, "range": [self.range_start, self.range_end], "range_cut": True}      # (cut at the chain's joints, as Alias)
        extra = {}
        if self.orientation == "SURFACE_NORMAL":
            ss = _input_surfaces(context)
            if not ss:
                self.report({'INFO'}, "Profile Orientation Surface Normal: pick the surface too")
                return {'CANCELLED'}
            sc_ = context.scene
            extra = {"orientation": "SURFACE_NORMAL", "surfaces": [ss[0].name],
                     "tol": max(float(getattr(sc_, "surfcore_tol_position", 1e-5)), 1e-9)}   # scene units already
        elif to_srf:
            ss = _input_surfaces(context)
            if not ss:
                self.report({'INFO'}, "Rotate to Target: pick the target surface too (or set Profile target to Curve)")
                return {'CANCELLED'}
            extra = {"orientation": "TARGET", "target_kind": "SURFACE", "surfaces": [ss[0].name]}
            if self.use_profile_point:
                extra["profile_point"] = self.profile_point
        elif guided:
            sc_ = context.scene
            extra = {"orientation": self.orientation, "scaling": self.scaling,
                     "tol": max(float(getattr(sc_, "surfcore_tol_position", 1e-5)), 1e-9)}   # scene units already
            if self.orientation == "TARGET" and self.use_profile_point:
                extra["profile_point"] = self.profile_point
        if self.orientation == "NATURAL":       # the manipulators and how they blend
            extra = {"transition": self.transition}
            try:
                m = json.loads(self.manips) if self.manips else None
            except ValueError:
                m = None
            if m:
                extra["manips"] = m
        spec = {**extra, "tool": "PROFILE", "rule": "ALIAS2027B", "curves": names, "profiles": nprof,
                "frame": self.frame_travel, **ex, **reb}
        res = self.run(context, lambda g: {**spec, "piece": [g[1], g[2]]}, "profile", self._groups(cs[0], spec, nprof, npath))
        if res == {'FINISHED'} and to_srf and self.touch_line == "CURVE":
            self._touch(context, {**extra, "tool": "PROFILE", "rule": "ALIAS2027B", "curves": names,
                                  "profiles": nprof, "frame": self.frame_travel})
        made = context.view_layer.objects.active
        if res == {'FINISHED'} and self.orientation == "NATURAL" and made is not None \
                and (self.options.is_invoke or self.options.is_repeat):
            from .profileman import start_later  # Alias: the manipulators along the rail
            start_later(made.name)
        return res


def _first_input_object(inputs):
    it = inputs[0]
    return object_named(it[1])


class SURFCORE_OT_rail(_CurveTool, bpy.types.Operator):
    """Rail surface: generation curve(s) swept along one or two rails (pick the profiles first, then the rails)"""
    bl_idname = "surfcore.rail"
    bl_label = "Rail Surface"

    profiles: IntProperty(name="Generation curves", default=1, min=1, max=10,
                         description="Generation curves picked first (Alias: 1, 2 or 2+); the surface runs through each, with three or more from the first to the last")
    end_scale: FloatProperty(name="End scale (1 rail)", default=1.0, min=0.0)
    cont_gen_start: EnumProperty(name="Start Generation", items=RAIL_ITEMS, default="G0",
                                 description="Continuity to the surface whose edge the first generation curve is")
    cont_gen_end: EnumProperty(name="End Generation", items=RAIL_ITEMS, default="G0",
                               description="Continuity at the second generation curve (with two)")
    cont_rail1: EnumProperty(name="Rail 1", items=RAIL_ITEMS, default="G0",
                             description="Continuity to the surface whose edge the first rail is")
    cont_rail2: EnumProperty(name="Rail 2", items=RAIL_ITEMS, default="G0",
                             description="Continuity to the surface whose edge the second rail is")
    explicit_control: bpy.props.BoolProperty(name="Explicit Control", default=False,
                                             description="Set the degree and spans of the result (Alias option)")
    deg_gen: IntProperty(name="Generation Degree", default=3, min=1, max=9)
    deg_path: IntProperty(name="Rail Degree", default=3, min=1, max=9)
    spans_gen: IntProperty(name="Generation Spans", default=1, min=1, max=100)
    spans_path: IntProperty(name="Rail Spans", default=1, min=1, max=100)
    sweep_mode: EnumProperty(name="Sweep Mode (1 rail)", default="NATURAL", items=[
        ("NATURAL", "Natural", "The generation curve turns with the rail, keeping its angle to it (Alias)"),
        ("PARALLEL", "Parallel", "The generation curve keeps its original orientation (Alias)"),
        ("VIEW", "View", "The generation curve turns only in the plane of Sweep Projection, so its angle to the rail stays as "
                         "seen square to that plane (Alias)")])
    sweep_projection: EnumProperty(name="Sweep Projection", default="USER", items=[
        ("USER", "User", "The plane square to the View Plane vector"), ("XY", "XY", "The XY plane"),
        ("XZ", "XZ", "The XZ plane"), ("YZ", "YZ", "The YZ plane")])
    view_vector: FloatVectorProperty(name="View Plane", size=3, default=(1.0, 0.0, 0.0),
                                     description="The vector square to the plane the generation curve turns in (Alias: 1, 0, 0)")
    max_new_spans: IntProperty(name="Max. New Spans", default=10, min=0, max=50,
                               description="Most spans inserted on each edge to reach its continuity (Alias: 10)")
    insert_mid: bpy.props.BoolProperty(name="Insert at Midpoint", default=False,
                                       description="New spans go into the middle of the span with the largest continuity deviation; off: "
                                                   "where the deviation is largest (Alias' stored default: off)")
    colinear_gen_start: bpy.props.BoolProperty(name="Colinear Gen. 1", default=True, description=COLINEAR_TIP)
    colinear_gen_end: bpy.props.BoolProperty(name="Colinear Gen. 2", default=True, description=COLINEAR_TIP)
    colinear_rail1: bpy.props.BoolProperty(name="Colinear Rail 1", default=True, description=COLINEAR_TIP)
    colinear_rail2: bpy.props.BoolProperty(name="Colinear Rail 2", default=True, description=COLINEAR_TIP)
    rebuild_gen_start: bpy.props.BoolProperty(name="Rebuild Start Generation", default=False, description=REBUILD_TIP)
    rebuild_gen_end: bpy.props.BoolProperty(name="Rebuild End Generation", default=False, description=REBUILD_TIP)
    rebuild_gen_inner: bpy.props.BoolProperty(name="Rebuild Interior Gen. Curves", default=False, description=REBUILD_TIP)
    rebuild_rail1: bpy.props.BoolProperty(name="Rebuild Rail 1", default=False, description=REBUILD_TIP)
    rebuild_rail2: bpy.props.BoolProperty(name="Rebuild Rail 2", default=False, description=REBUILD_TIP)
    curve_segments: bpy.props.BoolProperty(name="Curve Segments", default=False,
                                           description="Use only a part of the curves (one generation curve; Alias: off)")
    seg_gen1: FloatVectorProperty(name="Gen. 1 Segment", size=2, default=(0.0, 1.0), min=0.0, max=1.0,
                                  description="Start and end, as fractions of the curve's parameter range")
    seg_rail1: FloatVectorProperty(name="Rail 1 Segment", size=2, default=(0.0, 1.0), min=0.0, max=1.0,
                                   description="Start and end, as fractions of the curve's parameter range")
    seg_rail2: FloatVectorProperty(name="Rail 2 Segment", size=2, default=(0.0, 1.0), min=0.0, max=1.0,
                                   description="Start and end, as fractions of the curve's parameter range")
    rotate_xform: FloatProperty(name="Rotate Xform (1 rail)", default=0.0, min=-3600.0, max=3600.0,
                                description="One rail: the generation curve turns about the rail by this angle "
                                            "(degrees) from start to end (Alias' default 0)")
    transform_control: EnumProperty(name="Transform Control", default="SCALE", items=[
        ("SCALE", "Scale", "Two rails: the generation curve scaled proportionally to stay on both rails (Alias' "
                           "default)"),
        ("NONPROP", "Non-Prop Scale", "Two rails: scaled only along the line joining the rails; across it the "
                                      "generation curve keeps its size"),
        ("ROTATE", "Rotate no-Trim", "Two rails, one generation curve: kept rigid as it sweeps along Rail 1, while rotating to "
                                     "maintain contact with Rail 2 (not scaled)"),
        ("ROTATE_TRIM", "Rotate & Trim", "As Rotate no-Trim, rebuilt to stay within the boundary of the second rail")])
    sweep_pivot: EnumProperty(name="Sweep Pivot", default="CLOSEST", items=[
        ("CLOSEST", "Closest", "The pivots are the closest points on the input curves"),
        ("ON", "On Curve", "The pivots at the Gen. / Rail Pivot Parameter on the two curves"),
        ("OFF", "Off Curve", "The generation pivot a point in space (Gen. Space Pivot), the rail pivot on the rail")])
    gen_pivot: FloatProperty(name="Gen. Pivot Parameter", default=0.0, min=0.0, max=1.0,
                             description="Where the generation pivot is, as a fraction of the curve's parameter range")
    rail_pivot: FloatProperty(name="Rail Pivot Parameter", default=0.0, min=0.0, max=1.0,
                              description="Where the rail pivot is, as a fraction of the curve's parameter range")
    space_pivot: FloatVectorProperty(name="Gen. Space Pivot", size=3, default=(0.0, 0.0, 0.0), subtype='TRANSLATION', unit='LENGTH',
                                     description="The 3D pivot point for the generation curve")
    fixed_curve: EnumProperty(name="Fixed Curve", default="RAIL", items=[
        ("GEN", "Gen", "Keep the generation curve fixed and move the rail"),
        ("RAIL", "Rail", "Keep the rail fixed and move the generation curve")])
    gen_blend: FloatProperty(name="Gen. Blend Value", default=0.5, min=0.0, max=1.0,
                             description="Two generation curves, two rails: where the blend between them is even "
                                         "(0.5, Alias' default); toward 1 the first curve's shape holds longer, "
                                         "toward 0 the second's")

    def draw(self, context):
        lay = self.layout
        one = self.profiles == 1                # Alias: Scale / Rotate Xform, pivots and Fixed Curve with one generation curve only
        for p in ("profiles", "sweep_mode") + (("sweep_pivot", "fixed_curve", "end_scale", "rotate_xform") if one else ()) \
                + ("transform_control",) + (("gen_blend",) if self.profiles == 2 else ()) + RAIL_BOUNDS + ("explicit_control",):
            lay.prop(self, p)
            if p == "sweep_mode" and self.sweep_mode == "VIEW":
                lay.prop(self, "sweep_projection")
                if self.sweep_projection == "USER":
                    lay.prop(self, "view_vector")
            if p == "sweep_pivot" and self.sweep_pivot != "CLOSEST":
                lay.prop(self, "gen_pivot" if self.sweep_pivot == "ON" else "space_pivot")
                lay.prop(self, "rail_pivot")
        if not self.explicit_control and any(getattr(self, b) in ("G1", "G2") for b in RAIL_BOUNDS):
            row = lay.row(align=True)               # Alias: Colinear Options (Continuity Options, without Explicit Control)
            for b in RAIL_BOUNDS:
                sub = row.row(align=True)
                sub.active = getattr(self, b) in ("G1", "G2")
                sub.prop(self, "colinear_" + b[5:], toggle=True)
        used = [getattr(self, b) for b in RAIL_BOUNDS]
        if not self.explicit_control and ("POSITION" in used or not all(getattr(self, "colinear_" + b[5:]) for b, v in zip(RAIL_BOUNDS, used) if v in ("G1", "G2"))):
            lay.prop(self, "max_new_spans")             # (colinear boundaries are met exactly, no spans are added there; beside one kept in position they are)
            lay.prop(self, "insert_mid")
        if self.explicit_control:
            for p in ("deg_gen", "deg_path", "spans_gen", "spans_path"):
                lay.prop(self, p)
        for p in ("rebuild_gen_start",) + (("rebuild_gen_end",) if self.profiles > 1 else ()) \
                + (("rebuild_gen_inner",) if self.profiles > 2 else ()) + ("rebuild_rail1", "rebuild_rail2"):
            lay.prop(self, p)
        if self.profiles == 1:
            lay.prop(self, "curve_segments")
            if self.curve_segments:
                for p in ("seg_gen1", "seg_rail1", "seg_rail2"):
                    lay.prop(self, p)

    def _without_points(self, inputs):
        """The inputs without a first or last generation curve of no length (the side of a surface closed to a point) where both rails run into it: the
        surface then ends in that point by itself. (inputs, the place of the one left out or None); inputs None: told that it cannot be built."""
        from .pointedge import name_of, points_in
        n, bad = self.profiles, points_in(inputs)
        if not bad:
            return inputs, None
        curves = [np.array(rail_input_curve(it)[2], dtype=np.float64) for it in inputs]
        rails, i = curves[n:], bad[0]
        if len(bad) == 1 and n > 1 and i in (0, n - 1) and len(rails) == 2 \
                and all(min(np.linalg.norm(r[e] - curves[i][0]) for e in (0, -1)) <= 1e-6 * np.linalg.norm(np.ptp(r, axis=0)) for r in rails):
            self.report({'INFO'}, f"Rail: {name_of(inputs[i])} has no length: the surface runs into that point, where the rails meet")
            return inputs[:i] + inputs[i + 1:], i
        self.report({'WARNING'}, f"Rail: {' and '.join(name_of(inputs[k]) for k in bad)} {'has' if len(bad) == 1 else 'have'} no length"
                    + (" (it can be the first or last of several generation curves, where two rails meet)" if i < n else ""))
        return None, None

    def execute(self, context):
        from .edges import edge_key, picked
        items = [(o.name, ["C", o.name]) for o in _input_curves(context)]
        items += [(edge_key(e), ["E", e[0], e[1]]) for e in picked(context.scene)]
        order = {n: i for i, n in enumerate(_pick_order)}
        items.sort(key=lambda it: order.get(it[0], -1))
        inputs = [it[1] for it in items][:self.profiles + 2]
        if len(inputs) < self.profiles + 1:
            self.report({'INFO'}, "Pick the generation curve(s), then one or two rails (curves or surface edges)")
            return {'CANCELLED'}
        inputs, gone = self._without_points(inputs)
        if inputs is None:
            return {'CANCELLED'}
        # (gone: the options of the boundaries that are left)
        level = {key: getattr(self, key) for key in RAIL_BOUNDS}
        straight = {key: getattr(self, "colinear_" + key[5:]) for key in RAIL_BOUNDS}
        if gone is not None:
            one, other = ("cont_gen_start", "cont_gen_end") if gone == 0 else ("cont_gen_end", "cont_gen_start")
            level[one], straight[one] = (level[other], straight[other]) if gone == 0 and self.profiles == 2 else ("G0", True)
            if gone == 0 and self.profiles == 2:
                level[other] = "G0"
        # as Alias: continuity applies to inputs that are surface edges (Pick > Edge); a plain curve has
        # no surface to be tangent to (one lying on several edges would be ambiguous)
        neighbours = {str(k): [it[1], it[2]] for k, it in enumerate(inputs) if it[0] == "E"}
        spec = {"tool": "RAIL", "rule": "ALIAS2027", "inputs": inputs, "curves": [it[1] for it in inputs if it[0] == "C"],
                "surfaces": sorted({it[1] for it in inputs if it[0] == "E"} | {n[0] for n in neighbours.values()}),
                "profiles": self.profiles - (gone is not None), "end_scale": self.end_scale, "neighbours": neighbours}
        if spec["profiles"] > 2:
            spec["gens"] = "ALIAS2027"          # (without it, histories of v0.484.0 and older: four spans along the rails, one rail: two curves)
        if abs(self.rotate_xform) > 1e-12:
            spec["rotate"] = self.rotate_xform
        if self.sweep_mode != "NATURAL":
            spec["sweep_mode"] = self.sweep_mode
            if self.sweep_mode == "VIEW":
                spec["view_plane"] = list({"XY": VEC["Z"], "XZ": VEC["Y"], "YZ": VEC["X"]}.get(self.sweep_projection, self.view_vector))
        if self.transform_control == "NONPROP" or abs(self.gen_blend - 0.5) > 1e-9:
            spec["rail_opts"] = [self.gen_blend, self.transform_control == "NONPROP"]
        if self.transform_control in ("ROTATE", "ROTATE_TRIM") and self.profiles == 1:
            spec["transform"] = self.transform_control
        if self.profiles == 1 and self.sweep_pivot != "CLOSEST":
            spec["pivot"] = {"mode": self.sweep_pivot, "rail": round(self.rail_pivot, 6)}
            if self.sweep_pivot == "ON":
                spec["pivot"]["gen"] = round(self.gen_pivot, 6)
            else:
                spec["pivot"]["space"] = list(self.space_pivot)
        if self.profiles == 1 and self.fixed_curve == "GEN":
            spec["fixed"] = "GEN"
        p = self.profiles
        rebuild = sorted({k for k, on in [(0, self.rebuild_gen_start), (p - 1, self.rebuild_gen_end and p > 1),
                                          (p, self.rebuild_rail1), (p + 1, self.rebuild_rail2)] if on}
                         | (set(range(1, p - 1)) if self.rebuild_gen_inner else set()))
        if gone is not None:
            rebuild = [k - (k > gone) for k in rebuild if k != gone]
        if rebuild:
            spec["rebuild"] = [k for k in rebuild if k < len(inputs)]
        if self.curve_segments and p == 1:
            segs = {str(k): [round(x, 6) for x in r] for k, r in enumerate((self.seg_gen1, self.seg_rail1, self.seg_rail2))
                    if k < len(inputs) and tuple(r) != (0.0, 1.0)}
            if segs:
                spec["segments"] = segs
        for key in RAIL_BOUNDS:
            spec[key] = level[key]
        off = [b for b in RAIL_BOUNDS if not straight[b] and level[b] in ("G1", "G2")
               and not self.explicit_control]
        if off:                                     # (older specs: colinear on every boundary)
            spec["colinear_off"] = off
        if (off or "POSITION" in [spec[key] for key in RAIL_BOUNDS]) and not self.explicit_control:
            if self.max_new_spans != 10:
                spec["max_new_spans"] = self.max_new_spans
            if self.insert_mid:
                spec["insert_mid"] = True
        if self.explicit_control:
            spec["explicit"] = {"deg_gen": self.deg_gen, "deg_path": self.deg_path, "spans_gen": self.spans_gen,
                                "spans_path": self.spans_path}
        return self.run(context, lambda g: spec, "rail", [[_first_input_object(inputs)]])


from .fflange import VARIABLE_ITEMS, variable_opts          # noqa: E402 (Fillet Flange has the same)


class SURFCORE_OT_tube_flange(_CurveTool, bpy.types.Operator):
    """Tube Flange: a circular section centred on a curve on a surface (sweep angle), then a flange extension
    (pick the curve, then the surface, or surface edges with Pick > Edge)"""
    bl_idname = "surfcore.tube_flange"
    bl_label = "Tube Flange"
    continuity: EnumProperty(name="Continuity", items=[
        ("G1_CIRCULAR", "G1 Circular", "A circular arc of the radius (as Alias)"),
        ("G1_TANGENT", "G1 Tangent", "Alias' G1 Tangent section (Center radius, Form factor)"),
        ("G2_CURVATURE", "G2 Curvature", "Alias' G2 Curvature section (Center radius, Form factor)")],
        default="G1_CIRCULAR")
    radius: FloatProperty(name="Radius", default=0.01, min=1e-6, unit='LENGTH')
    center_radius: FloatProperty(name="Center radius", default=0.005, min=1e-6, unit='LENGTH',
                                 description="Smallest radius of curvature of the section (Alias: 5 mm)")
    form: FloatProperty(name="Form factor", default=0.5, min=0.1, max=2.0)
    wall_rule: bpy.props.StringProperty(default="ALIAS2027", options={'HIDDEN', 'SKIP_SAVE'})      # (Parting line's draft as Alias; "": before v0.485)
    META_KEEP = ("wall_rule",)
    flange_type: EnumProperty(name="Type", items=[
        ("SWEEP", "Sweep angle", "The tube turns over the Sweep Angle"),
        ("PARTING", "Parting line", "The flange runs along the pull vector tilted by the Draft Angle (Alias)")],
        default="SWEEP")
    parting_angle: FloatProperty(name="Draft Angle", default=0.0, min=-89.0, max=89.0,
                                 description="Parting line: tilt of the flange from the pull vector (degrees)")
    pull_vector: EnumProperty(name="Parting Line Vector", items=[
        ("X", "X", ""), ("Y", "Y", ""), ("Z", "Z", ""),
        ("VIEW", "View", "The view direction when the tool ran (toward the eye)"),
        ("PICKED", "Picked", "A construction vector (its name in Picked Vector)")],
                              default="Z", description="Parting line pull direction (Alias' default Z)")
    picked_vector: bpy.props.StringProperty(name="Picked Vector",
                                            description="Parting Line Vector Picked: the name of a construction vector")
    sc_view: bpy.props.FloatVectorProperty(size=3, default=(0.0, 0.0, 0.0), options={'HIDDEN', 'SKIP_SAVE'})
    sweep: FloatProperty(name="Sweep angle", default=90.0, min=1.0, max=180.0)      # Alias default 90
    flange: bpy.props.BoolProperty(name="Create flange", default=True)                  # Alias default on
    modify_range: bpy.props.BoolProperty(name="Modify range", default=False,
                                         description="Build along only part of the curve (Alias' Tube Flange Range)")
    range_start: FloatProperty(name="Start", default=0.0, min=0.0, max=1.0,
                               description="Fraction of the curve's length")
    range_end: FloatProperty(name="End", default=1.0, min=0.0, max=1.0, description="Fraction of the curve's length")
    length: FloatProperty(name="Flange length", default=0.01, min=0.0, unit='LENGTH')
    flip: bpy.props.BoolProperty(name="Flip", default=False,
                                 description="The tube turns against the surface normal (Alias' Tube Flip)")
    variable: EnumProperty(name="Variable", default="OFF", items=VARIABLE_ITEMS)
    end_radius: FloatProperty(name="End Radius", default=0.01, min=1e-6, unit='LENGTH', description="Variable: the radius at the curve's end")
    end_angle: FloatProperty(name="End Angle", default=90.0, min=-89.0, max=180.0,
                             description="Variable: the Sweep angle (Parting line: the Draft Angle) at the curve's end")
    end_length: FloatProperty(name="End Length", default=0.01, min=0.0, unit='LENGTH', description="Variable: the flange length at the curve's end")
    explicit_control: bpy.props.BoolProperty(name="Explicit Control", default=False,
                                             description="Choose the degrees along and across and the most spans "
                                                         "along (Alias option)")
    u_degree: IntProperty(name="(Length) U Degree", default=5, min=1, max=9, description="Degree along the curve")
    v_degree: IntProperty(name="(Section) V Degree", default=5, min=3, max=6,
                          description="Degree of the sections (Alias: 3 to 6)")
    max_spans: IntProperty(name="Max. Spans", default=100, min=1, max=1000,
                           description="Most spans along: spans are halved until within tolerance or this many")
    __annotations__.update(chain_props())       # Chain Select, Surface Type

    def draw(self, context):
        lay = self.layout
        own = ("radius",) if self.continuity == "G1_CIRCULAR" else ("center_radius", "form")
        for p in ("continuity", *own, "flip", "flange_type", "sweep", "flange", "length", "variable", "modify_range", "explicit_control"):
            if p == "length" and not self.flange:
                continue
            if p == "sweep" and self.flange_type == "PARTING":
                lay.prop(self, "parting_angle")
                lay.row().prop(self, "pull_vector", expand=True)
                if self.pull_vector == "PICKED":
                    lay.prop_search(self, "picked_vector", context.scene, "objects")
                continue
            lay.prop(self, p)
            if p == "variable" and self.variable != "OFF":
                lay.prop(self, "end_" + self.variable.lower())
            if p == "modify_range" and self.modify_range:
                lay.prop(self, "range_start")
                lay.prop(self, "range_end")
        if self.explicit_control:
            for p in ("u_degree", "v_degree", "max_spans"):
                lay.prop(self, p)
        draw_props(lay, self)

    def execute(self, context):
        cs = _input_curves(context)
        ss = _input_surfaces(context)
        from .trimedge import picked_with
        edges, _left = picked_with(context, cs)
        runs = []
        if cs and self.chain_select:
            from .chainrun import picked_runs
            runs, cs = picked_runs(context, cs, ss, True)
        if edges and self.chain_select:         # ... the runs of two or more edges
            from .chainrun import edge_runs
            more = [r for r in edge_runs(context, edges) if len(r) > 1]
            runs, edges = runs + more, [e for e in edges if not any(e == x for r in more for x, _s in r)]
        from .surfedit import COS_KEY
        under = {c.name: object_named(json.loads(c.get(COS_KEY, "{}")).get("surface", "")) for c in cs}
        under = {n: o if o in ss or not ss else ss[0] for n, o in under.items()}        # (several curves: each on its own one of the picked surfaces)
        if not runs and not edges and (not cs or not ss) or None in under.values():
            self.report({'INFO'}, "Pick a curve on a surface and the surface")
            return {'CANCELLED'}
        # as Alias: the tube and the flange are two surfaces
        vary = variable_opts(self)
        parts = ["tube", "flange"] if self.flange and _longest({"length": self.length, **vary}) > 0 else ["tube"]
        pdir = None
        if self.flange_type == "PARTING":
            from .fflange import resolve_vector
            try:
                pdir = resolve_vector(self, context, self.pull_vector)
            except ValueError as e:
                self.report({'WARNING'}, f"Tube Flange: {e}")
                return {'CANCELLED'}
        from . import sc
        opts = {"radius": self.radius, "sweep": self.sweep, "length": self.length if self.flange else 0.0, "flip": self.flip, "tip": True,
                "flange_type": self.flange_type, "parting_angle": self.parting_angle, "pull_vector": self.pull_vector, **vary,
                **({"continuity": self.continuity, "center_radius": self.center_radius, "form": self.form} if self.continuity != "G1_CIRCULAR" else {}),
                **({"ball": True} if self.wall_rule else {}), **({"pull_dir": pdir} if pdir is not None else {}),
                **({"range": True, "range_start": self.range_start, "range_end": self.range_end} if self.modify_range else {}),
                **({"explicit": {"explicit": True, "u_degree": self.u_degree, "v_degree": self.v_degree,
                                 "max_spans": self.max_spans}} if self.explicit_control else {})}
        side = {c.name: _tube_side(sc, curve_world(c), surface_world(under[c.name].name)) for c in cs}
        specs = {(c, p): {"tool": "TFLANGE", "rule": "STATIONS", "curves": [c.name], "surfaces": [under[c.name].name], "side": side[c.name],
                          "part": p, **opts} for c in cs for p in parts}
        specs.update({(bpy.data.objects[n], p, e): {"tool": "TFLANGE", "rule": "STATIONS", "curves": [], "surfaces": [n], "edge": e,
                                                    "side": 1.0, "part": p, **opts} for n, e in edges for p in parts})
        for run in runs:                        # Chain Select: built through along the run
            from .chainrun import base_spec, keeps_right, members, result
            at = run[0][1] if isinstance(run[0][0], tuple) else run[0][0]
            try:
                spec = base_spec("TFLANGE", run, surface_type=self.surface_type, chain_select=True, rule="STATIONS", **opts)
                spec["tube_side"] = _run_tube_side(sc, spec) if "inputs" not in spec else 1.0 if keeps_right(spec) else -1.0
                specs.update({(at, p, k, *run[0][0]) if "inputs" in spec else (at, p, k): {**spec, "part": p, "k": k} for k in members(spec, result(sc, spec)) for p in parts})
            except (ValueError, ZeroDivisionError, np.linalg.LinAlgError) as e:
                self.report({'WARNING'}, f"Tube Flange: {at.name} ...: {e}")
        res = self.run(context, lambda g: specs[tuple(g)], "tube flange", list(specs))
        if res == {'FINISHED'}:
            filletcheck.warn(self, context.selected_objects)
        return res


class SURFCORE_OT_draft(_CurveTool, bpy.types.Operator):
    """Draft: a surface leaving each picked curve at a draft angle to the pull direction"""
    bl_idname = "surfcore.draft"
    bl_label = "Draft"
    description = classmethod(tip)
    draft_type: EnumProperty(name="Type", items=[
        ("DRAFT", "Draft", "Along the pull direction (Alias' default)"),
        ("NORMAL", "Normal", "Along the normal of the surface under a curve on surface or a picked surface edge; "
                             "the angle tilts it")], default="DRAFT")
    pull: EnumProperty(name="Pull direction", items=AXES + [
        ("VIEW", "View", "Toward the viewer, as the view was when the tool started"),
        ("VECTOR", "Vector", "The vector below (Alias' pull vector, default 0 0 1)"),
        ("PICKED", "Picked", "A construction vector (Picked Vector; Retain Vector here or in Trim makes one)")],
        default="Z")
    pull_vector: bpy.props.FloatVectorProperty(name="Pull vector", size=3, default=(0.0, 0.0, 1.0))
    picked_vector: bpy.props.StringProperty(name="Picked Vector",
                                            description="Pull direction Picked: the name of a construction vector")
    retain_vector: bpy.props.BoolProperty(name="Retain Vector", default=False, options={'SKIP_SAVE'},
                                          description="Keep the pull direction as a construction vector at the 3D cursor and go on with it: Pull "
                                                      "direction stands on Picked, the draft follows the vector (Alias' Retain Vector)")
    sc_retained: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})      # (Retain Vector's: made again after the options window's undo)
    sc_before: bpy.props.StringProperty(default="", options={'HIDDEN'})     # (kept for the next runs: the retained vector and the Pull direction before it)
    angle: FloatProperty(name="Draft angle", default=0.0, min=-89.0, max=89.0)   # Alias default 0
    length: FloatProperty(name="Length", default=0.01, unit='LENGTH')   # Alias default 10 mm
    variable: EnumProperty(name="Variable", default="OFF", items=[
        ("OFF", "Off", "One angle and length along the curve"),
        ("ANGLE", "Angle", "From Draft angle at the curve's start to End Angle at its end"),
        ("LENGTH", "Length", "From Length at the curve's start to End Length at its end")])
    end_angle: FloatProperty(name="End Angle", default=0.0, min=-89.0, max=89.0, description="Variable: the angle at the curve's end")
    end_length: FloatProperty(name="End Length", default=0.01, unit='LENGTH', description="Variable: the length at the curve's end")
    # the manipulators set in the view (draftman.py): [[position 0 .. 1, Draft angle, Length], ...] as JSON; two or more replace
    # Variable (belongs to one result: the next run starts with one angle and length)
    draft_points: bpy.props.StringProperty(name="Manipulators", default="", options={'HIDDEN', 'SKIP_SAVE'})
    side_rule: bpy.props.StringProperty(default="ALIAS2027", options={'HIDDEN', 'SKIP_SAVE'})      # (draftcorner.draft_sides; "": older drafts)
    META_KEEP = ("draft_points", "side_rule")
    modify_range: bpy.props.BoolProperty(name="Modify Range", default=False, description="Build along only part of the curve")
    range_start: FloatProperty(name="Start", default=0.0, min=0.0, max=1.0, description="Fraction of the curve's length")
    range_end: FloatProperty(name="End", default=1.0, min=0.0, max=1.0, description="Fraction of the curve's length")
    intersect_flanges: bpy.props.BoolProperty(
        name="Intersect Flanges", default=False,
        description="Where two of the curves share an end point: the surfaces are extended and trimmed to their intersection")
    miter_mode: EnumProperty(name="Corners", default="TRIM_CONVERT", items=[
        ("TRIM", "Trim", "The extended surfaces, trimmed at their intersection"),
        ("TRIM_CONVERT", "Trim Convert", "Untrimmed surfaces that end there")])
    flip: bpy.props.BoolProperty(name="Flip side", default=False,
                                 description="The tilt on the other side of the curve, as Flip Angle (shown when a script or an older draft has it on)")
    flip_surface: bpy.props.BoolProperty(name="Flip Surface", default=False,
                                         description="The surface on the other side of the curve: every ruling reversed")
    flip_angle: bpy.props.BoolProperty(name="Flip Angle", default=False,
                                       description="Switches positive and negative draft angles (Alias option)")
    angle_calc: EnumProperty(name="Angle Calculation", default="ROT3D", items=[
        ("ROT3D", "3D Rotation", "The surface's draft is the angle (its normal at the angle to the plane normal to "
                                 "the pull); Alias' default"),
        ("ROT2D", "2D Rotation", "The pull tilted by the angle in the plane normal to the curve's projected tangent "
                                 "(the same for a curve in a plane normal to the pull)")])
    radial: bpy.props.BoolProperty(name="Radial", default=False,
                                   description="The rulings square to the curve; the surface's draft is the angle everywhere, as with 3D Rotation. The same "
                                               "for a curve in a plane normal to the pull (Alias option)")
    refit: bpy.props.BoolProperty(name="Refit", default=True,
                                  description="Radial: the lines across run straight on in the surface (degree 2 across) and the surface is refitted along the curve "
                                              "(Alias option, on as soon as Radial is on). Not with Explicit Control, a crown, To Surface, Single Surface, a variable "
                                              "angle or length, or Length Mode Projected on an edge")
    length_mode: EnumProperty(name="Length Mode", items=[
        ("DEFAULT", "Default", "The surface is built to Length (Alias' default)"),
        ("PROJECTED", "Projected", "Length is the offset from the curve along the pull direction, from an edge the distance off its surface; with a draft "
                                   "angle the surface is longer (Length / cos angle)")], default="DEFAULT")
    to_surface: bpy.props.BoolProperty(name="To Surface", default=False,
                                       description="The length comes from a bounding surface (the picked surface, or "
                                                   "Bound): each ruling ends on it (Alias option)")
    bound: bpy.props.StringProperty(name="Bound", description="To Surface: the bounding surface's name",
                                    options={'SKIP_SAVE'})
    single_surface: bpy.props.BoolProperty(name="Single Surface", default=False,
                                           description="Double Sided: one surface through both sides (Alias option, "
                                                       "off: two surfaces)")
    double_sided: bpy.props.BoolProperty(name="Double Sided", default=False,
                                         description="A second draft along the opposite pull direction (Alias option)")
    explicit_control: bpy.props.BoolProperty(name="Explicit Control", default=False,
                                             description="Set the degree and spans along the curve (Alias option): "
                                                         "the exact draft edge fitted with them")
    span_mode: EnumProperty(name="Uniform Spans", default="EXPLICIT", items=[
        ("EXPLICIT", "Explicit", "Spans uniform spans (Alias' default)"),
        ("MAXIMUM", "Maximum", "Halve every span until the rulings are within 0.1 deg of the draft direction, at "
                               "most Spans spans"),
        ("MAX_PER_DEG", "Maximum Spans/Deg", "As Maximum (Alias' option; no difference found in Alias 2027.1)")])
    spans: IntProperty(name="Spans", default=1, min=1, max=100, description="Explicit: the spans along (Alias "
                                                                              "default 1)")
    u_degree: IntProperty(name="U Degree", default=5, min=1, max=9, description="Along the curve (Alias default 5)")
    v_degree: IntProperty(name="V Degree", default=1, min=1, max=9, description="Across (Alias default 1)")
    max_spans: IntProperty(name="Spans", default=100, min=1, max=100,
                           description="Maximum: at most this many spans (Alias default 100)")
    crown_mode: EnumProperty(name="Crown Mode", items=CROWN_MODES, default="OFF")
    crown_proportional: FloatProperty(name="Crown Height", default=0.0, min=-1.0, max=1.0, precision=3,
                                      description="Proportional: the crown height as a fraction of the width "
                                                  "(Alias' default 0)")
    crown_absolute: FloatProperty(name="Crown Height", default=0.0, unit='LENGTH',
                                  description="Absolute: the crown height (Alias' default 0)")
    crown_flip: bpy.props.BoolProperty(name="Crown Flip", default=False, description="The crown on the other side")
    crown_shape: FloatProperty(name="Crown Shape", default=1.0, min=0.05, max=20.0,
                               description="1: one centre CV row (degree 2, Alias' default); otherwise degree 3 with "
                                           "two centre rows at Shape / 3 of the width from each edge (both in the middle from 1.5; Alias)")
    crown_position: FloatProperty(name="Crown Position", default=0.0, min=-1.0, max=1.0,
                                  description="Moves the crown from the middle (0, Alias' default) toward either edge "
                                              "(-1 .. 1: the middle at (1 + Position) / 2 of the width; Alias)")
    crown_type: EnumProperty(name="Crown Type", default="CENTRAL", items=[
        ("CENTRAL", "Central", "Both edges follow the draft angle, the crown is in the middle"),
        ("END", "End", "The edge on the curve follows the draft angle; the crown height is measured at the far "
                       "edge from the draft line")])
    __annotations__["chain_select"] = chain_props()["chain_select"]         # (Alias' mo_draft_pick_chain: off)
    sc_view: bpy.props.FloatVectorProperty(size=3, default=(0.0, 0.0, 0.0), options={'HIDDEN', 'SKIP_SAVE'})

    def draw(self, context):
        lay = self.layout
        for p in ("draft_type", "pull", "pull_vector", "angle", "flip_angle", "angle_calc", "radial", "to_surface", "length",
                  "length_mode", "flip", "flip_surface", "double_sided", "single_surface", "explicit_control"):
            if p == "flip" and not self.flip:
                continue
            if p == "pull_vector" and self.pull != "VECTOR" or p == "single_surface" and not self.double_sided:
                continue
            if self.draft_type == "NORMAL" and p in ("pull", "pull_vector", "single_surface", "explicit_control",
                                                     "to_surface", "angle_calc", "radial"):
                continue
            if p == "angle_calc" and self.radial:
                continue
            if self.to_surface and p in ("length", "length_mode"):
                continue
            lay.prop(self, p)
            if p == "radial" and self.radial:
                row = lay.row()
                row.enabled = self._can_refit()
                row.prop(self, "refit")
            if p == "to_surface" and self.to_surface:
                lay.prop_search(self, "bound", context.scene, "objects")
            if p == "pull" and self.draft_type == "DRAFT":
                if self.pull == "PICKED":
                    lay.prop_search(self, "picked_vector", context.scene, "objects")
                else:
                    lay.prop(self, "retain_vector")
        if self.explicit_control:
            for p in ("u_degree", "v_degree", "span_mode"):
                lay.prop(self, p)
            lay.prop(self, "spans" if self.span_mode == "EXPLICIT" else "max_spans")
        n = len(self._manips())
        if n > 1:
            lay.label(text=f"{n} manipulators along the curve (set in the view)")
        else:
            lay.prop(self, "variable")
            if self.variable != "OFF" and not (self.variable == "LENGTH" and self.to_surface):
                lay.prop(self, "end_angle" if self.variable == "ANGLE" else "end_length")
        lay.prop(self, "modify_range")
        if self.modify_range:
            lay.prop(self, "range_start")
            lay.prop(self, "range_end")
        lay.prop(self, "intersect_flanges")
        if self.intersect_flanges:
            lay.row().prop(self, "miter_mode", expand=True)
        lay.prop(self, "chain_select")
        draw_crown(self, lay)

    def _can_refit(self):
        """Radial's Refit is there for one angle and one length (the others were not recorded in Alias)."""
        return not (self.explicit_control or self.to_surface or self.double_sided and self.single_surface or crown_spec(self)
                    or self.variable != "OFF" or len(self._manips()) > 1)

    def _retained(self, context, pull=None):
        """Retain Vector as Alias 2027.1: the direction `pull` left as a construction vector, which is the pull direction from then on (Picked)."""
        if pull is None and not self.sc_retained and self.sc_before:        # its vector is gone (undone, deleted, another file): as it was before
            was = json.loads(self.sc_before)
            if was["vector"] == self.picked_vector and object_named(self.picked_vector) is None:
                self.pull, self.sc_before = was["pull"], ""
                return False
        before = self.pull
        if pull is not None:
            self.sc_retained = json.dumps({"dir": [float(x) for x in pull]})
            self.pull = "PICKED"
        self.retain_vector = False
        if self.pull == "PICKED" and self.sc_retained:
            info = json.loads(self.sc_retained)
            ob = bpy.data.objects.get(info.get("name", ""))
            if ob is None or ob.get("sc_construction") != "VECTOR":
                from .trimtool import construction_vector
                ob = construction_vector(context, info["dir"])
                if "at" in info:
                    ob.matrix_world.translation = info["at"]
                context.view_layer.update()
                self.sc_retained = json.dumps({**info, "at": list(ob.matrix_world.translation), "name": ob.name})
                self.picked_vector = ob.name
                if before != "PICKED":
                    self.sc_before = json.dumps({"vector": ob.name, "pull": before})
        return True

    def execute(self, context):
        from .edges import picked
        cs = _input_curves(context)
        edges = [e for e in picked(context.scene) if e[0] in bpy.data.objects]
        if not cs and not edges:
            self.report({'INFO'}, "Pick curves, or surface edges (Pick > Edge or the Round tool)")
            return {'CANCELLED'}
        from .pointedge import told
        if told(self, "Draft", [["C", o.name] for o in cs] + [["E", *e] for e in edges], ""):
            return {'CANCELLED'}
        flip = -1.0 if self.flip else 1.0
        if self.draft_type == "NORMAL":
            return self._normal(context, cs, edges, flip)
        if self.pull == "PICKED" and not self._retained(context):
            self.report({'INFO'}, "Draft: the retained vector is gone, Pull direction stands where it stood before it")
        if self.pull == "VIEW":
            from .curveedit import view_axis
            pull = list(view_axis(self, context))
        elif self.pull == "VECTOR":
            v = np.array(self.pull_vector, dtype=np.float64)
            if np.linalg.norm(v) < 1e-12:
                self.report({'INFO'}, "Draft: the pull vector is zero")
                return {'CANCELLED'}
            pull = list(map(float, v / np.linalg.norm(v)))
        elif self.pull == "PICKED":
            from .curveedit import picked_vector_axis
            try:
                pull = list(picked_vector_axis(self.picked_vector))
            except ValueError as e:
                self.report({'WARNING'}, f"Draft: {e}")
                return {'CANCELLED'}
        else:
            pull = list(VEC[self.pull])
        if self.retain_vector and self.pull != "PICKED":
            self._retained(context, pull)

        way = {}
        if self.chain_select and cs:            # each curve's own draft, all on one side: they meet in the same ruling
            from . import sc
            from .chainrun import same_way
            from .trimtool import chain_of
            cs += sorted({o for c in cs for o in chain_of(context, c)} - set(cs), key=lambda o: o.name)
            way = dict(zip([c.name for c in cs], same_way(sc, [curve_world(c) for c in cs], [c.name for c in cs])))

        if self.side_rule:                      # free curves: the side as Alias, curves that meet all to one side
            from . import sc
            from .draftcorner import draft_sides
            from .surfedit import COS_KEY
            free = [c for c in cs if COS_KEY not in c]
            tol = 2.0 * max(float(getattr(context.scene, "surfcore_tol_position", 1e-5)), 1e-9)
            way.update(zip([c.name for c in free], draft_sides(sc, [curve_world(c) for c in free], pull, tol)))

        ang = -self.angle if self.flip_angle else self.angle
        length = self.length
        if self.length_mode == "PROJECTED":     # Alias: Length is the offset along the pull direction
            length = self.length / max(math.cos(math.radians(ang)), 1e-6)

        def spec_for(g):
            # Double Sided: the second draft goes along -pull with every ruling the first one's reversed
            # (one straight surface through the curve), as Alias 2027.1 (alias_check/DRAFT_2027.md)
            sgn = g[-1]
            pl = [c * sgn for c in pull]
            rot = "3D" if self.angle_calc == "ROT3D" else "2D"
            if len(g) == 2:
                return {"tool": "DRAFT", "curves": [g[0].name], "pull": pl, "angle": ang,
                        "length": length, "side": flip * way.get(g[0].name, 1.0), "fit": "ALIAS", "rot": rot}
            return {"tool": "DRAFT", "curves": [], "surfaces": [g[0].name], "edge": g[1], "pull": pl,
                    "angle": ang, "length": length,
                    "side": _edge_draft_side(g[0], g[1], pull) * flip, "fit": "ALIAS", "rot": rot,
                    **({"away": sgn} if self.length_mode == "PROJECTED" else {})}
        single = self.double_sided and self.single_surface
        signs = (1.0, -1.0) if self.double_sided and not single else (1.0,)
        if self.flip_surface:                   # Alias: the draft Double Sided puts on the other side
            signs = tuple(-s for s in signs)
        groups = [[c, sg] for c in cs for sg in signs] + [[bpy.data.objects[n], e, sg] for n, e in edges for sg in signs]
        cr = crown_spec(self)
        sp0 = (lambda g: {**spec_for(g), "crown": cr}) if cr else spec_for
        if self.to_surface:                     # Alias: To Surface takes the length from a bounding surface
            from . import is_surface
            owners = {n for n, _e in edges}
            if not object_named(self.bound):
                cand = [o for o in context.selected_objects if is_surface(o) and not o.get("sc_display")
                        and o.name not in owners]
                if not cand:
                    self.report({'INFO'}, "Draft To Surface: pick the bounding surface too (or name it in Bound)")
                    return {'CANCELLED'}
                self.bound = cand[-1].name
            sp1 = sp0
            sp0 = lambda g: {**sp1(g), "bound": self.bound}
        if self.radial:                         # (no key without it: histories stay as they were)
            sp2 = sp0
            refit = self.refit and self._can_refit()
            sp0 = lambda g: {**(q := sp2(g)), "radial": True, **({"refit": True} if refit and "away" not in q else {})}
        if self.pull == "PICKED":               # the draft follows the vector ("meshes": the inputs that are neither curve nor surface)
            sp3 = sp0
            sp0 = lambda g: {**sp3(g), "picked_vector": self.picked_vector, "pull_way": g[-1], "meshes": [self.picked_vector]}
        sp = sp0
        if single:
            sp = lambda g: {**sp0(g), "single": True}
        if self.explicit_control:
            ex = {"degree": self.u_degree, "v_degree": self.v_degree, "max_spans": self.max_spans,
                  "span_mode": self.span_mode, "spans": self.spans,
                  "tol": max(float(getattr(context.scene, "surfcore_tol_position", 1e-5)), 1e-9)}
            return _draft_run(self, context, lambda g: {**sp(g), "explicit": ex}, groups)
        return _draft_run(self, context, sp, groups)


def _draft_manips(self):
    """The manipulators of the options (draft_points), [] for one angle and length."""
    try:
        rows = json.loads(self.draft_points or "[]")
    except ValueError:
        return []
    return sorted(tuple(map(float, r)) for r in rows) if len(rows) > 1 else []


def _draft_run(self, context, spec_for, groups, joints=()):
    """Multi-Surface Draft's last step, for both types: the manipulators (or Variable: two at the ends), Modify Range and
    Intersect Flanges go into the histories, then the surfaces are built. joints: [(group, end, group, end)] of a chain
    (Type Normal)."""
    specs = [spec_for(g) for g in groups]
    to_surface = any("bound" in sp for sp in specs)
    rows = self._manips()
    if not rows and self.variable != "OFF" and not (self.variable == "LENGTH" and to_surface):
        rows = [(0.0, self.angle, self.length), (1.0, self.end_angle if self.variable == "ANGLE" else self.angle,
                                                 self.end_length if self.variable == "LENGTH" else self.length)]
    for sp in specs:
        if rows:
            def angle_of(a):
                a = -a if self.flip_angle else a
                return a if sp["tool"] == "DRAFT" else math.copysign(90.0 - a, sp["angle"])
            sp["points"] = [[s, angle_of(a), ln] for s, a, ln in rows]
            sp["angle"], sp["length"] = sp["points"][0][1], rows[0][2]
            if self.length_mode == "PROJECTED" and not to_surface:
                sp["projected"] = True                          # divided by the cosine of the angle at each place
        if self.modify_range:
            sp["range"] = [self.range_start, self.range_end]
    if self.intersect_flanges and len(groups) > 1:
        try:
            _draft_corners(self, context, groups, specs)
        except ValueError as e:
            self.report({'WARNING'}, f"Draft: {e}")
            return {'CANCELLED'}
    if joints:                                  # Chain Select of Type Normal: neighbours meet exactly (chainrun.joined)
        from .chainrun import add_joints
        add_joints(specs, joints)
    todo = iter(specs)
    res = self.run(context, lambda g: next(todo), "draft", groups)
    act = context.view_layer.objects.active
    if res == {'FINISHED'} and act is not None and (self.options.is_invoke or self.options.is_repeat):
        from .draftman import is_draft, start_later         # Alias: the angle / length manipulators on the curve
        if is_draft(act):
            start_later(act.name)
    return res


def _draft_corners(self, context, groups, specs):
    """Intersect Flanges: each history gets its neighbours at the curve's two ends ("miter"); their inputs are its inputs as well
    (after its own), so that it follows them."""
    from . import sc
    from .draftcorner import corner_partners, curve_range
    from .edges import edge_curve
    tol = max(float(getattr(context.scene, "surfcore_tol_position", 1e-5)), 1e-9)
    for sgn in sorted({g[-1] for g in groups}):
        idx = [i for i, g in enumerate(groups) if g[-1] == sgn]
        crvs = [edge_curve(surface_world(groups[i][0].name), specs[i]["edge"]) if "edge" in specs[i] else curve_world(groups[i][0])
                for i in idx]
        if self.modify_range:
            crvs = [curve_range(sc, c, self.range_start, self.range_end) for c in crvs]
        partner, turn = corner_partners(crvs, 2.0 * tol)
        for i, t in zip(idx, turn):             # one side along a chain (an edge's side is away from its surface already)
            if "edge" not in specs[i] and not (self.chain_select and self.draft_type == "NORMAL") \
                    and not (self.side_rule and self.draft_type == "DRAFT" and "sc_cos" not in groups[i][0]):    # (sides set already)
                specs[i]["side"] *= t
        plain = [{"surfaces": [], **{k: specs[i][k] for k in ("curves", "surfaces", "edge", "side") if k in specs[i]}} for i in idx]
        for i, ps in zip(idx, partner):
            if any(ps):
                near = [p and {**plain[p[0]], "end": p[1]} for p in ps]
                for key in ("curves", "surfaces"):
                    specs[i][key] = list(dict.fromkeys([*specs[i].get(key, []), *(n for p in near if p for n in p[key])]))
                specs[i].update(miter=near, miter_mode=self.miter_mode, miter_rule="ALIAS2027", tol=tol)


def _draft_normal(self, context, cs, edges, flip):
    """Multi-Surface Draft Type Normal (as Alias 2027.1, alias_check/DRAFT_2027.md): along the surface normal under a
    curve on surface or a picked edge, the draft angle tilting it (flange angle 90 - angle), fitted as Type Draft;
    Double Sided adds the one with every ruling reversed, Flip Surface builds that one, the crown as in Type Draft. Free curves are refused (Alias: Flange from Curve off)."""
    from .surfedit import COS_KEY
    ang = -self.angle if self.flip_angle else self.angle
    length = self.length
    if self.length_mode == "PROJECTED":
        length = self.length / max(math.cos(math.radians(ang)), 1e-6)
    signs = (1.0, -1.0) if self.double_sided else (1.0,)
    if self.flip_surface:
        signs = tuple(-s for s in signs)
    crown = crown_spec(self)
    groups, free = [], []
    turn, found, meets = {}, {}, []
    if self.chain_select and cs:                # Chain Select: the tangent curves too, each drafted on its own, all on one side
        from . import sc
        from .chainrun import Run, joint_ends, picked_runs
        from .surfedit import sworld
        runs, _rest = picked_runs(context, [c for c in cs if COS_KEY in c], [], True)
        for run in runs:
            surfs = list(dict.fromkeys(s for _c, s in run))
            R = Run(sc, [curve_world(c) for c, _s in run], [sworld(s) for s in surfs], [surfs.index(s) for _c, s in run],
                    names=[c.name for c, _s in run])
            for m in R.members:                 # (the run's side and normal: as most of its length says, chainrun.Run)
                c, so = run[m.idx]
                turn[c.name] = (m.sign, (-1.0 if m.rev else 1.0) * m.sign)
                found[c.name] = so
                if c not in cs:
                    cs.append(c)
            meets += [(run[a.idx][0].name, ea, run[b.idx][0].name, eb) for a, ea, b, eb in joint_ends(R)]
    for c in cs:
        so = found.get(c.name) or (object_named(json.loads(c[COS_KEY]).get("surface", "")) if COS_KEY in c else None)
        if so is None:
            free.append(c.name)
            continue
        groups += [[c, so, sg] for sg in signs]
    groups += [[bpy.data.objects[n], e, sg] for n, e in edges for sg in signs]
    if not groups:
        self.report({'INFO'}, "Draft Type Normal: pick curves on surface or surface edges (free curves: Type Draft)")
        return {'CANCELLED'}

    def spec_for(g):
        sp = {"tool": "FLANGE", "angle": g[-1] * (90.0 - ang), "length": length, "side": flip * g[-1], "rule": "ALIAS2027", "tip": True,
              **({"crown": crown} if crown else {}), **({"away": g[-1]} if self.length_mode == "PROJECTED" else {})}
        if g[0].name in turn:                   # a member of a chain: along the run's normal, to the run's side
            n_sign, s_sign = turn[g[0].name]
            sp.update(angle=sp["angle"] * n_sign, side=sp["side"] * s_sign)
        if isinstance(g[1], str):
            return {**sp, "curves": [], "surfaces": [g[0].name], "edge": g[1]}
        return {**sp, "curves": [g[0].name], "surfaces": [g[1].name]}
    at = {(g[0].name, g[-1]): i for i, g in enumerate(groups) if not isinstance(g[1], str)}
    pairs = [(at[a, sg], ea, at[b, sg], eb) for a, ea, b, eb in meets for sg in signs if (a, sg) in at and (b, sg) in at]
    r = _draft_run(self, context, spec_for, groups, pairs)
    if free:
        self.report({'INFO'}, f"Draft Type Normal: free curves skipped ({', '.join(free)})")
    return r


def _draft_single(Sa, Sb):
    """Multi-Surface Draft, Double Sided with Single Surface (as Alias 2027.1, alias_check/DRAFT_2027.md): the two
    drafts share the curve and their rulings lie on one line, so one surface runs from the far edge of the second to
    the far edge of the first, degree 1 across, the parameter across -1 .. 1 (the curve at 0, as Alias)."""
    du, dv, ku, kv, nu, nv, pa, wa = Sa
    pb = Sb[6]
    if Sb[:6] != Sa[:6] or wa is not None or Sb[7] is not None:
        raise ValueError("Single Surface: the two sides do not match (build them as two surfaces)")
    A = np.array(pa, float).reshape(nu, nv, 3)
    B = np.array(pb, float).reshape(nu, nv, 3)
    if nv == 2 and dv == 1 and np.allclose(A[:, 0], B[:, 0], atol=1e-9 * (1 + np.abs(A).max())):
        P = np.stack([B[:, 1], A[:, 1]], axis=1)
        return (du, 1, list(ku), [-1.0, -1.0, 1.0, 1.0], nu, 2, [tuple(map(float, q)) for q in P.reshape(-1, 3)], None)
    if nu == 2 and du == 1 and np.allclose(A[0], B[0], atol=1e-9 * (1 + np.abs(A).max())):
        P = np.stack([B[1], A[1]], axis=0)
        return (1, dv, [-1.0, -1.0, 1.0, 1.0], list(kv), 2, nv, [tuple(map(float, q)) for q in P.reshape(-1, 3)], None)
    raise ValueError("Single Surface: the drafts are not ruled from the curve")


SURFCORE_OT_draft._normal = _draft_normal
SURFCORE_OT_draft._manips = _draft_manips


def _edge_draft_side(ob, edge, pull):
    """+1 / -1 so that a positive draft angle tilts away from the surface the edge belongs to."""
    from . import sc
    from .edges import edge_curve
    from .trimedge import inward, is_trim, middle
    if is_trim(edge):
        try:
            _p, tg, inner = inward(ob.name, edge)
        except ValueError:                      # no ribbon along it (it ends in a cone's tip): its middle alone
            tg, inner = middle(ob.name, edge)
        return -1.0 if np.dot(inner, np.cross(np.array(pull), tg)) > 0 else 1.0
    S = surface_world(ob.name)
    c = edge_curve(S, edge)
    t = 0.5 * (c[1][c[0]] + c[1][-c[0] - 1])
    p, tg = (np.array(v) for v in sc.curve_eval(c, t, 1)[:2])
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    mid = np.array(sc.surface_eval(S, [(0.5 * (ku[du] + ku[-du - 1]), 0.5 * (kv[dv] + kv[-dv - 1]))])[0][0])
    out = np.cross(np.array(pull), tg)
    return -1.0 if np.dot(mid - p, out) > 0 else 1.0


class SURFCORE_OT_flange(_CurveTool, bpy.types.Operator):
    """Flange: a surface leaving a curve on a surface at an angle to it (pick the curve, then the surface)"""
    bl_idname = "surfcore.flange"
    bl_label = "Flange"
    angle: FloatProperty(name="Angle", default=90.0, min=-180.0, max=180.0)
    length: FloatProperty(name="Length", default=0.05, unit='LENGTH')
    radius: FloatProperty(name="Fillet radius", default=0.0, min=0.0, unit='LENGTH',
                          description="Above 0: Fillet Flange (an arc of this radius, then the straight flange)")
    flip: bpy.props.BoolProperty(name="Flip side", default=False)

    def execute(self, context):
        cs = _input_curves(context)
        ss = _input_surfaces(context)
        if not cs or not ss:
            self.report({'INFO'}, "Pick a curve on a surface and the surface")
            return {'CANCELLED'}
        tool = "FFLANGE" if self.radius > 0 else "FLANGE"
        return self.run(context, lambda g: {"tool": tool, "curves": [g[0].name], "surfaces": [ss[0].name],
                                            "angle": self.angle, "length": self.length, "radius": self.radius,
                                            "side": -1.0 if self.flip else 1.0}, "flange", [[c] for c in cs])


def _side_toward_most(sc, S, other, n=13):
    """+1 / -1: the side of surface S (along its normal) on which most of `other` lies."""
    return -1.0 if _side_score(sc, S, other, n) < 0 else 1.0


def _side_toward_set(sc, S, others, n=9):
    """+1 / -1: the side of surface S on which most of the surfaces `others` lie."""
    return -1.0 if sum(_side_score(sc, S, o, n) for o in others) < 0 else 1.0


def _side_score(sc, S, other, n=13):
    """Samples of `other` on the + side of S minus those on the - side."""
    du, dv, ku, kv = other[0], other[1], other[2], other[3]
    us = np.linspace(ku[du], ku[-du - 1], n)
    vs = np.linspace(kv[dv], kv[-dv - 1], n)
    pts = sc.surface_eval(other, [(u, v) for u in us for v in vs])[0]
    score = 0
    for p in pts:
        u, v, _d = sc.surface_closest(S, tuple(p))
        q, nrm = sc.surface_eval(S, [(u, v)])
        side = float(np.dot(np.array(p) - np.array(q[0]), np.array(nrm[0])))
        if abs(side) > 1e-9 * (1.0 + float(np.linalg.norm(p))):
            score += 1 if side > 0 else -1
    return score


_set_overlay = {"names": [], "handle": None}


def _draw_set_overlay():
    """Surface Fillet: the surfaces of set 1 outlined (blue) while set 2 is picked."""
    names = _set_overlay["names"]
    if not names:
        return
    import gpu
    from gpu_extras.batch import batch_for_shader
    from . import surface_tuple
    from .edges import EDGES, edge_points
    coords = []
    for n in names:
        ob = object_named(n)
        if ob is None:
            continue
        try:
            S = surface_tuple(ob, world=True)
            for e in EDGES:
                pts = edge_points(S, e, 33)
                for p0, p1 in zip(pts, pts[1:]):
                    coords += [tuple(p0), tuple(p1)]
        except (ValueError, IndexError, KeyError):
            continue
    if not coords:
        return
    shader = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    batch = batch_for_shader(shader, 'LINES', {"pos": coords})
    gpu.state.depth_test_set('NONE')
    shader.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
    shader.uniform_float("lineWidth", 4.0)
    shader.uniform_float("color", (0.25, 0.6, 1.0, 1.0))
    batch.draw(shader)


def _show_set(names):
    _set_overlay["names"] = list(names)
    if names and _set_overlay["handle"] is None:
        _set_overlay["handle"] = bpy.types.SpaceView3D.draw_handler_add(_draw_set_overlay, (), 'WINDOW', 'POST_VIEW')
    if not names and _set_overlay["handle"] is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_set_overlay["handle"], 'WINDOW')
        _set_overlay["handle"] = None
    for area in getattr(bpy.context.screen, "areas", []):
        if area.type == 'VIEW_3D':
            area.tag_redraw()


SECTIONS = [
    ("G0_CHAMFER", "G0 Chamfer", "A straight section between the contact lines (position continuous with both surfaces)"),
    ("G1_CIRCULAR", "G1 Circular", "Circular section of constant radius (rolling ball)"),
    ("G1_TANGENT", "G1 Tangent", "Tangent to both surfaces; Center Radius is the radius of curvature in the "
                                 "middle of the section, Form Factor its shape (Alias default)"),
    ("LEAD", "Lead", "A cubic between the contacts of the rolling ball (Radius); Knee Ratio x Radius is its radius "
                     "of curvature in the middle (Alias' Lead)"),
    ("G2_CURVATURE", "G2 Curvature", "Curvature continuous with both surfaces: a degree 5 section, its inner CVs "
                                     "placed as Alias' (Form Factor); on curved surfaces they follow the surface's curvature"),
    ("G3_CURVATURE", "G3 Curvature", "Continuous in curvature and its rate of change: a degree 7 section"),
    ("CURVATURE_ARC", "Curvature-Arc", "Curvature continuous with both surfaces, with an arc in the middle: degree 5, "
                                       "3 spans (Form Factor, Arc Range)"),
    ("BIAS", "Bias", "A degree 7 section between the contacts of the rolling ball (Radius) that leans toward one set "
                     "(Bias Factor); Knee Ratio opens or tightens its middle")]
# the sections without Center Radius: their contacts are those of the ball of the Radius
BALL_SECTIONS = ("G1_CIRCULAR", "G0_CHAMFER", "LEAD", "BIAS")
# Explicit Control's V Degree with a section of its own (Alias 2027.1, alias_check/FILLET_SECTIONS_2027.md; G2 7:
# Symmetric Fillet); other degrees above the section's raise it
V_DEGREES = {"G1_CIRCULAR": (3, 4, 6), "G1_TANGENT": (3, 4, 6), "G2_CURVATURE": (6, 7)}
# the V Degrees that count for the other sections; any other one leaves the section as it is (Alias 2027.1, FILLET_SECTIONS_2027.md)
V_RAISED = {"G0_CHAMFER": range(1, 10), "G1_CIRCULAR": range(6, 10), "G1_TANGENT": range(6, 10), "G2_CURVATURE": range(6, 10)}


TRIM_TYPE_ITEMS = [
    ("AUTOMATIC", "Automatic", "The surfaces trimmed at the contact lines"),
    ("COS", "Curves on Surface", "Curves on the surfaces along the contact lines, not trimmed"),
    ("OFF", "Off", "Neither")]


class SURFCORE_OT_surface_fillet(FlowOptions, _CurveTool, bpy.types.Operator):
    """Surface Fillet between two sets of surfaces (Alias defaults: G1 Tangent section, center radius 5 mm).
    Pick the surfaces of set 1, Enter, the surfaces of set 2, Enter"""
    bl_idname = "surfcore.surface_fillet"
    bl_label = "Surface Fillet"
    construction: EnumProperty(name="Construction Type", items=[
        ("RADIUS", "Radius", "The section is set by a radius (or center radius); the contact lines follow (Alias default)"),
        ("ARC_CHORD", "Arc (Chord)", "The contact lines are set by a width (Chord Length or Tangent Length); the radius "
                                     "follows at every station, so the width stays where the corner angle changes"),
        ("BUILD_THEO", "Build Theoretical", "The contact lines are measured from the surfaces' intersection (the "
                                            "theoretical edge): both the same straight distance from it, the Tangent "
                                            "Length, or the Chordal Length apart (G1 Tangent / G1 Circular)")],
        default="RADIUS")
    chordal_type: EnumProperty(name="Specify", items=[
        ("TANGENT", "Tangent length", "The distance from each contact line along the surface tangent to the corner "
                                      "where the two tangent lines meet"),
        ("CHORD", "Chordal length", "The straight distance between the two contact lines (Alias default)")],
        default="CHORD")
    chord_distance: FloatProperty(name="Length", default=0.01, min=1e-6, unit='LENGTH')   # metres; Alias 10 mm
    use_min_radius: bpy.props.BoolProperty(name="Use Minimum Radius", default=False,
                                           description="Arc (Chord): the section never drops below Minimum Radius; "
                                                       "the Form Factor is raised where needed (up to 2; Alias, off)")
    min_radius: FloatProperty(name="Minimum Radius", default=0.00314, min=1e-6, unit='LENGTH')   # Alias 3.14 mm
    section: EnumProperty(name="Section Type", items=SECTIONS, default="G1_TANGENT")
    specify: EnumProperty(name="Specify", items=[
        ("CENTER", "Center Radius", "The radius of curvature in the middle of the section (Alias default)"),
        ("RADIUS", "Radius", "The radius of the rolling ball that sets the contact lines")], default="CENTER")
    center_radius: FloatProperty(name="Center Radius", default=0.005, min=1e-6, unit='LENGTH')   # metres; Alias 5 mm
    form: FloatProperty(name="Form Factor", default=0.5, min=0.1, max=2.0,
                        description="Shape of the section (Alias: 0.5; Alias takes 0.1 .. 2.0)")
    radius: FloatProperty(name="Radius", default=0.01, min=1e-6, unit='LENGTH')   # metres; Alias default 10 mm
    curvature: EnumProperty(name="Curvature", items=[
        ("BOTH", "Both sides", "The G2 / G3 section takes the curvature of both sets (Alias default)"),
        ("SIDE1", "Side 1", "Only the first set's curvature; on the second set the section keeps to the tangent line"),
        ("SIDE2", "Side 2", "Only the second set's curvature")], default="BOTH")
    knee_ratio: FloatProperty(name="Knee Ratio", default=1.0, min=0.5, max=100.0,
                              description="Lead section: its radius of curvature in the middle / the Radius (Alias: 1.0); "
                                          "larger values pull the middle toward the corner. Bias: the same against "
                                          "the ball's arc")
    range_factor: FloatProperty(name="Arc Range", default=1.0, min=0.1, max=1.0,
                                description="Curvature-Arc: how much of the section the arc in the middle takes "
                                            "(Alias: 1.0; below 0.1 counts as 0.1)")
    bias_factor: FloatProperty(name="Bias Factor", default=0.5, min=0.01, max=0.99,
                               description="Bias: 0.5 symmetric, below it the section turns near the first set, above it "
                                           "near the second")
    variable: bpy.props.BoolProperty(name="Variable", default=False,
                                     description="Variable radius (Alias: Variable mode, off): the radius runs from "
                                                 "Start Radius at the first end of the fillet to End Radius at the other; "
                                                 "the section lies between the contacts of the ball of that radius; "
                                                 "one surface per side")
    # Variable's own Section Type: G1 Circular as the variable fillet had before (scripts and stored options without it)
    variable_section: EnumProperty(name="Section Type", items=SECTIONS, default="G1_CIRCULAR",
                                   description="Variable: the section between the contacts of the ball of the radius there")
    # Variable's own Specify: Radius as the variable fillet had before (Alias' window shows Center Radius for G1 Tangent)
    variable_specify: EnumProperty(name="Specify", items=[
        ("CENTER", "Center Radius", "The radii are the section's radius of curvature in its middle"),
        ("RADIUS", "Radius", "The radii are the rolling ball's")], default="RADIUS")
    end_radius: FloatProperty(name="End Radius", default=0.02, min=1e-6, unit='LENGTH')
    mid_radius: FloatProperty(name="Mid Radius", default=0.0, min=0.0, unit='LENGTH',
                              description="Above 0: the radius at Mid Position along the fillet (smooth in between)")
    mid_position: FloatProperty(name="Mid Position", default=0.5, min=0.01, max=0.99, subtype='FACTOR')
    radius_points: bpy.props.StringProperty(name="More Points", default="",
                                            description="More radius points along the fillet: 'position radius_mm, ...', "
                                                        "position 0..1 from the start, e.g. '0.25 8, 0.75 12'")
    surface_type: EnumProperty(name="Surface Type", items=[
        ("SINGLE", "Single surface", "One fillet surface along all picked surfaces"),
        ("MULTIPLE", "Multiple surfaces", "One fillet surface per pair of touching input surfaces (Alias default)"),
        ("BEZIER", "Bezier surfaces", "One single-span (Bezier) surface per span along")], default="MULTIPLE")
    explicit_control: bpy.props.BoolProperty(name="Explicit Control", default=False,
                                             description="Set the degrees and the spans along yourself (Alias: off)")
    u_degree: IntProperty(name="U Degree (along)", default=5, min=1, max=9)
    v_degree: IntProperty(name="V Degree (across)", default=5, min=1, max=9,
                          description="Degree across: G1 Circular and G1 Tangent from 3, G2 Curvature from 5, G0 Chamfer any; "
                                      "Lead (3), Bias and G3 (7), Curvature-Arc (5) keep theirs, as in Alias")
    uniform: bpy.props.BoolProperty(name="Uniform Spans", default=False,
                                    description="A fixed number of spans along each surface instead of the fewest within tolerance")
    spans: IntProperty(name="Spans", default=1, min=1, max=100)
    max_spans: IntProperty(name="Maximum Spans", default=100, min=1, max=100)
    # Surfcore's own, not in Alias (singlespan.py)
    single_span: bpy.props.BoolProperty(name="Single Span", default=False,
                                        description="Not in Alias: patches of one span each way (at most degree 7), G2 to each other; where one cannot "
                                                    "follow the fillet within the scene's tolerances the edge is divided into more patches")
    single_most: IntProperty(name="Maximum Patches", default=24, min=1, max=200, description="Single Span: the most patches along one fillet")
    single_at: bpy.props.StringProperty(name="Patches End At", default="", options={'SKIP_SAVE'},
                                        description="Single Span: points in space (scene units) where a patch ends: 'x y z, x y z'")
    single_avoid: bpy.props.StringProperty(name="No Patch Ends At", default="", options={'SKIP_SAVE'},
                                           description="Single Span: points where no patch ends: 'x y z, x y z'; a fourth number is the distance to keep "
                                                       "along the fillet (none: the fillet's width)")
    META_KEEP = ("single_at", "single_avoid")
    ONLY_WITH = {n: "single_span" for n in ("single_span", "single_most", "single_at", "single_avoid")}    # (stored only with it on)
    crown_mode: EnumProperty(name="Crown Mode", items=CROWN_MODES, default="OFF")
    crown_proportional: FloatProperty(name="Crown Height", default=0.0, min=-1.0, max=1.0, precision=3,
                                      description="Proportional: the crown height as a fraction of the width "
                                                  "(Alias' default 0)")
    crown_absolute: FloatProperty(name="Crown Height", default=0.0, unit='LENGTH',
                                  description="Absolute: the crown height (Alias' default 0)")
    crown_flip: bpy.props.BoolProperty(name="Crown Flip", default=False, description="The crown on the other side")
    crown_shape: FloatProperty(name="Crown Shape", default=1.0, min=0.05, max=20.0,
                               description="1: one centre CV row (degree 2, Alias' default); otherwise degree 3 with "
                                           "two centre rows at Shape / 3 of the width from each edge (both in the middle from 1.5; Alias)")
    crown_position: FloatProperty(name="Crown Position", default=0.0, min=-1.0, max=1.0,
                                  description="Moves the crown from the middle (0, Alias' default) toward either edge "
                                              "(-1 .. 1: the middle at (1 + Position) / 2 of the width; Alias)")
    flip_a: bpy.props.BoolProperty(name="Flip side A", default=False)
    flip_b: bpy.props.BoolProperty(name="Flip side B", default=False)
    trim_type: EnumProperty(name="Trim Type", items=TRIM_TYPE_ITEMS, default="AUTOMATIC")       # Alias: automatic
    trim: bpy.props.BoolProperty(name="Trim", default=True, options={'HIDDEN', 'SKIP_SAVE'})    # (older scripts: trim_choice)
    set_a: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})
    set_b: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def _section(self, name=None):
        """The section name for the core: G2 / G3 with Curvature Side 1 / 2 get a suffix; after a colon a second value
        (Arc Range, Bias Factor) or the V Degree of Explicit Control where Alias has a section for it."""
        name = name or self.section
        if name == "CURVATURE_ARC":
            return f"{name}:{self.range_factor:.7g}"
        if name == "BIAS":
            return f"{name}:{self.bias_factor:.7g}"
        if name in ("G2_CURVATURE", "G3_CURVATURE") and self.curvature != "BOTH":
            name = f"{name}_{self.curvature}"
        if self.explicit_control and self.construction == "RADIUS" and self.v_degree in V_DEGREES.get(name.split("_SIDE")[0], ()):
            return f"{name}:V{self.v_degree}"
        return name

    def _across(self, name=None):
        """Explicit Control's V Degree for the core: the section's own one where Alias keeps that."""
        name = name or self.section
        if self.v_degree in V_RAISED.get(name, ()) or self.v_degree in V_DEGREES.get(name, ()):
            return self.v_degree
        return {"LEAD": 3, "BIAS": 7, "G3_CURVATURE": 7}.get(name, 5)

    def _most(self):
        """Maximum Spans; Uniform Spans' own number is not held back by it (Alias)."""
        return max(self.max_spans, self.spans) if self.uniform else self.max_spans

    def _shape(self, name=None):
        """The section's shape value for the core: the Knee Ratio for Lead and Bias, else the Form Factor."""
        return self.knee_ratio if (name or self.section) in ("LEAD", "BIAS") else self.form

    def _several(self):
        """More than one surface on a side (as picked)."""
        try:
            return len(json.loads(self.set_a or "[]")) > 1 or len(json.loads(self.set_b or "[]")) > 1
        except ValueError:
            return False

    def draw(self, context):
        col = self.layout.column()
        col.prop(self, "variable")
        if self.variable:
            col.prop(self, "construction")
            col.prop(self, "variable_section")
            vs = self.variable_section
            if self.construction != "RADIUS":
                col.prop(self, "chordal_type")
                word = "Chordal Length" if self.chordal_type == "CHORD" else "Tangent Length"
            elif vs not in BALL_SECTIONS:
                col.prop(self, "variable_specify")
                word = "Center Radius" if self.variable_specify == "CENTER" else "Radius"
            else:
                word = "Tangent Offset" if vs == "G0_CHAMFER" else "Radius"
            col.prop(self, "radius", text="Start " + word)
            col.prop(self, "end_radius", text="End " + word)
            col.prop(self, "mid_radius", text="Mid " + word)
            if self.mid_radius > 0:
                col.prop(self, "mid_position")
            col.prop(self, "radius_points")
            if vs in ("G2_CURVATURE", "G3_CURVATURE"):
                col.prop(self, "curvature")
            if vs == "BIAS":
                col.prop(self, "bias_factor")
            if vs in ("LEAD", "BIAS"):
                col.prop(self, "knee_ratio")
            elif vs not in BALL_SECTIONS:
                col.prop(self, "form")
            if vs == "CURVATURE_ARC":
                col.prop(self, "range_factor")
            if self.construction == "ARC_CHORD" and vs in FORM_SECTIONS:
                col.prop(self, "use_min_radius")
                if self.use_min_radius:
                    col.prop(self, "min_radius")
            if self.construction != "BUILD_THEO" or self._several():    # (Build Theoretical: the sets' fillet then)
                col.prop(self, "surface_type")
            if self.construction == "RADIUS":
                if vs == "G0_CHAMFER":
                    draw_crown(self, col)
                col.prop(self, "explicit_control")
                if self.explicit_control:
                    box = col.box()
                    box.prop(self, "u_degree")
                    box.prop(self, "v_degree")
                    if not self.single_span:
                        box.prop(self, "uniform")
                        box.prop(self, "spans" if self.uniform else "max_spans")
        else:
            col.prop(self, "construction")
            col.prop(self, "section")
            width = self.construction in ("ARC_CHORD", "BUILD_THEO")
            if width:
                col.prop(self, "chordal_type")
                col.prop(self, "chord_distance",
                         text="Chordal Length" if self.chordal_type == "CHORD" else "Tangent Length")
                if self.section in FORM_SECTIONS and self.construction == "ARC_CHORD":
                    col.prop(self, "use_min_radius")
                    if self.use_min_radius:
                        col.prop(self, "min_radius")
            else:
                if self.section not in BALL_SECTIONS:
                    col.prop(self, "specify")
                if self.section not in BALL_SECTIONS and self.specify == "CENTER":
                    col.prop(self, "center_radius")
                else:
                    # Alias: a chamfer's size is its Tangent Offset (the contacts of a ball of that radius)
                    col.prop(self, "radius", text="Tangent Offset" if self.section == "G0_CHAMFER" else "Radius")
            if self.section in ("G2_CURVATURE", "G3_CURVATURE"):
                col.prop(self, "curvature")
            if self.section == "BIAS":
                col.prop(self, "bias_factor")
            if self.section in ("LEAD", "BIAS"):
                col.prop(self, "knee_ratio")
            elif self.section not in BALL_SECTIONS:
                col.prop(self, "form")
            if self.section == "CURVATURE_ARC":
                col.prop(self, "range_factor")
            if self.section == "G0_CHAMFER":    # Alias: Crown Options for the G0 Chamfer only
                draw_crown(self, col)
            col.prop(self, "surface_type")
            col.prop(self, "explicit_control")
            if self.explicit_control:
                box = col.box()
                box.prop(self, "u_degree")
                box.prop(self, "v_degree")
                if not self.single_span:
                    box.prop(self, "uniform")
                    box.prop(self, "spans" if self.uniform else "max_spans")
        col.prop(self, "single_span")
        if self.single_span:
            box = col.box()
            for n in ("single_most", "single_at", "single_avoid"):
                box.prop(self, n)
        self.draw_flow(col, interior=self.surface_type != "SINGLE" and not self.variable and self.construction == "RADIUS")
        col.prop(self, "flip_a")
        col.prop(self, "flip_b")
        col.prop(self, "trim_type")

    # ------------------------------------------------------------ picking the two sets (Alias: set 1, Next, set 2)
    def _status(self, context):
        from .prompts import set_status
        n = len(_input_surfaces(context))
        if self._stage == 1:
            text = (f"Surface Fillet: ► Pick the surfaces of set 1 (click, Ctrl+click adds; {n} picked)"
                    "   Enter/Space: next set   Esc: cancel")
        else:
            m = len([o for o in _input_surfaces(context) if o.name not in self._a])
            text = (f"Surface Fillet: set 1 = {len(self._a)} surface(s), outlined blue.   ► Pick the surfaces of set 2 "
                    f"({m} picked)   Enter/Space: build   Esc: cancel")
        set_status(context, text)

    def _end(self, context):
        from .prompts import set_status
        _show_set([])
        set_status(context, None)

    def invoke(self, context, event):
        from . import prompts
        if self.set_a and self.set_b:
            return self.execute(context)
        picked = _input_surfaces(context)
        from .filletradius import is_variable_fillet, start_later
        if len(picked) == 1 and is_variable_fillet(picked[0]):   # a variable fillet: its radius manipulators
            start_later(picked[0].name)
            return {'CANCELLED'}
        if len(picked) == 2:                  # one surface per side picked already: build at once
            self.set_a, self.set_b = json.dumps([picked[0].name]), json.dumps([picked[1].name])
            return self.execute(context)
        self._a = []
        self._stage = 1
        if picked:                            # surfaces picked before the start: set 1
            self._a = [o.name for o in picked]
            self._next(context)
        prompts._session["id"] += 1
        self._sid = prompts._session["id"]
        prompts.running(self, self._end)
        self._status(context)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _next(self, context):
        from . import remember_selection
        self._stage = 2
        for o in context.selected_objects:
            o.select_set(False)
        remember_selection(context.view_layer)
        _show_set(self._a)

    def modal(self, context, event):
        from . import prompts
        if getattr(self, "_sid", None) != prompts._session["id"]:     # another tool was started
            if not prompts.stopped(self):       # (new_tool has run _end; the status bar is the new tool's)
                _show_set([])
            return {'CANCELLED'}
        if event.type == 'ESC' and event.value == 'PRESS':
            self._end(context)
            return {'CANCELLED'}
        if prompts.ctrl_click_adds(context, event):
            self._status(context)
            return {'RUNNING_MODAL'}
        if event.type in {'RET', 'NUMPAD_ENTER', 'SPACE'} and event.value == 'PRESS':
            cur = [o.name for o in _input_surfaces(context)]
            if self._stage == 1:
                if not cur:
                    self.report({'INFO'}, "Surface Fillet: pick the surfaces of set 1 first")
                    return {'RUNNING_MODAL'}
                self._a = cur
                self._next(context)
                self._status(context)
                return {'RUNNING_MODAL'}
            cur = [n for n in cur if n not in self._a]
            if not cur:
                self.report({'INFO'}, "Surface Fillet: pick the surfaces of set 2")
                return {'RUNNING_MODAL'}
            self.set_a, self.set_b = json.dumps(self._a), json.dumps(cur)
            self._end(context)
            return self.execute(context)
        self._status(context)
        return {'PASS_THROUGH'}

    def _mids(self, context):
        """The radius points between the ends: Mid Radius and the typed list (mm -> scene units)."""
        mids = [[self.mid_position, self.mid_radius]] if self.mid_radius > 0 else []
        per_mm = 0.001 / (context.scene.unit_settings.scale_length or 1.0)
        for part in self.radius_points.replace(";", ",").split(","):
            nums = part.split()
            if len(nums) != 2:
                continue
            try:
                t, r = float(nums[0]), float(nums[1])
            except ValueError:
                continue
            if 0.0 < t < 1.0 and r > 0.0:
                mids.append([t, r * per_mm])
        return sorted(mids)

    def _sets(self, context):
        """The two sets: as picked (set_a / set_b), else from the picked surfaces (two: one each)."""
        from . import is_surface
        if self.set_a and self.set_b:
            get = lambda js: [o for o in (object_named(n) for n in json.loads(js)) if o is not None and is_surface(o)]
            return get(self.set_a), get(self.set_b)
        ss = _input_surfaces(context)
        if len(ss) == 2:
            return [ss[0]], [ss[1]]
        return [], []

    def execute(self, context):
        self.side_note = noted.text = ""
        res = self._build(context)
        if res == {'FINISHED'}:
            filletcheck.warn(self, [context.view_layer.objects.active, *context.selected_objects], "; ".join(x for x in (self.side_note, noted.text) if x))
        return res

    def _build(self, context):
        A, B = self._sets(context)
        if not A or not B:
            self.report({'INFO'}, "Surface Fillet: pick the surfaces of set 1, Enter, then those of set 2, Enter")
            return {'CANCELLED'}
        self.set_a, self.set_b = json.dumps([o.name for o in A]), json.dumps([o.name for o in B])
        if set(o.name for o in A) & set(o.name for o in B):
            self.report({'WARNING'}, "Surface Fillet: a surface is in both sets")
            return {'CANCELLED'}
        if self.single_span:
            from .singlespan import refused
            why = refused(self)
            if why:
                self.report({'WARNING'}, f"Surface Fillet: {why}")
                return {'CANCELLED'}
        one_each, trim = len(A) == 1 and len(B) == 1, trim_choice(self)
        if one_each and self._over_ridge(A[0], B[0]):    # over a sharp ridge in one of them: as over two floors meeting in a crease
            one_each = False
        # (Surface Type Bezier: one surface per span, built by the sets' fillet as with several surfaces on a side)
        if self.variable and (not one_each or self.single_span or (self.surface_type == "BEZIER" and self.construction != "BUILD_THEO")):
            return self._variable_sets(context, A, B, trim)
        if self.variable:
            # the section between the contacts of the ball of the radius there (G1 Circular: as before; the others are
            # plain geometry, not compared with Alias). The other options as with a constant radius: Center Radius,
            # Explicit Control and Crown (Construction Type Radius), the widths of Arc (Chord) and Build Theoretical.
            vs = self.variable_section
            extra = {"end_radius": self.end_radius, "mids": self._mids(context), **self.flow_keys()}
            ex = self.explicit_control and self.construction == "RADIUS"
            sec = self._section(vs) if ex else self._section(vs).split(":V")[0]
            if self.construction == "BUILD_THEO":
                extra["theoretical"] = self.chordal_type
            elif self.construction == "ARC_CHORD":
                extra["width"] = self.chordal_type
                if self.use_min_radius and vs in FORM_SECTIONS:
                    extra["min_radius"] = self.min_radius
            else:
                if vs not in BALL_SECTIONS and self.variable_specify == "CENTER":
                    extra["kind"] = "CENTER"
                if ex:
                    extra["explicit"] = [self.u_degree, self._across(vs), self.spans if self.uniform else 0, self._most()]
                cr = crown_spec(self) if vs == "G0_CHAMFER" else None
                if cr:
                    extra["crown"] = cr
            res = make_fillet(self, context, [A[0], B[0]], sec, self.radius,
                              self._shape(vs) if sec != "G1_CIRCULAR" else self.form, self.flip_a,
                              self.flip_b, trim, extra)
            fil = context.view_layer.objects.active
            if res == {'FINISHED'} and fil is not None and (self.options.is_invoke or self.options.is_repeat):
                from .filletradius import start_later      # Alias: the radius manipulators along the fillet
                start_later(fil.name)
            return res
        if self.construction in ("ARC_CHORD", "BUILD_THEO"):
            if not one_each or self.single_span or (self.construction == "ARC_CHORD" and self.surface_type == "BEZIER"):
                return self._variable_sets(context, A, B, trim, constant=True)
            extra = {"width": self.chordal_type} if self.construction == "ARC_CHORD" else {"theoretical": self.chordal_type}
            if self.use_min_radius and self.section in FORM_SECTIONS and self.construction == "ARC_CHORD":
                extra["min_radius"] = self.min_radius
            extra.update(self.flow_keys())
            return make_fillet(self, context, [A[0], B[0]], self._section(), self.chord_distance, self._shape(), self.flip_a,
                               self.flip_b, trim, extra)
        classic = self.section == "G1_CIRCULAR" or (self.section == "G1_TANGENT" and self.specify == "CENTER")
        if one_each and classic and not self.explicit_control and not self.single_span and self.surface_type != "BEZIER":
            # the fillet checked in Alias (alias_check/FILLET_2027.md)
            r = self.center_radius if self.section == "G1_TANGENT" else self.radius
            return make_fillet(self, context, [A[0], B[0]], self.section, r, self.form, self.flip_a, self.flip_b, trim,
                               {**self.flow_keys()})
        center = self.section not in BALL_SECTIONS and self.specify == "CENTER"
        ex = self.explicit_control
        opts = {"section": self._section(), "radius": self.center_radius if center else self.radius, "center": center,
                "form": self._shape(), "surface_type": self.surface_type,
                "degree_along": self.u_degree if ex else 5, "degree_across": self._across() if ex else 0,
                "spans_along": self.spans if ex and self.uniform else 0,
                "max_spans": self._most() if ex else 24, **self.flow_keys()}
        cr = crown_spec(self) if self.section == "G0_CHAMFER" else None
        if cr:
            opts["crown"] = cr
        return make_fillet_sets(self, context, A, B, opts, self.flip_a, self.flip_b, trim)

    def _over_ridge(self, a, b):
        from . import sc
        from .filletkink import over_ridge
        loops = [[[tuple(q[:2]) for q in lp] for lp in input_loops({"surfaces": [o.name]}, 0) or []] for o in (a, b)]
        r = [self.chord_distance] if self.construction != "RADIUS" else [self.center_radius if self.specify == "CENTER" else self.radius]
        if self.variable:
            r = [self.radius, self.end_radius]
        return over_ridge(sc, surface_world(a.name), surface_world(b.name), loops, r)

    def _variable_sets(self, context, A, B, trim, constant=False):
        """Variable with several surfaces on a side (or Surface Type Bezier): the sets' fillet with the ball's radius following
        the points along the whole chain (position 0 .. 1 from the chain's start to its end; plain geometry, not compared with
        Alias). The points are the ball's radius, the sections' Center Radius or Arc (Chord)'s widths, each at every station
        from its own corner as with one surface per side, or Build Theoretical's lengths, each from the surfaces' intersection
        there. constant: Arc (Chord) or Build Theoretical (not Variable) with several surfaces on a side, the Length all along."""
        vs = self.section if constant else self.variable_section
        theo = self.construction == "BUILD_THEO"
        chord = self.construction == "ARC_CHORD"
        ex = self.explicit_control and not (chord or theo)
        sec = self._section(vs) if ex else self._section(vs).split(":V")[0]
        kind = None
        if chord or theo:                      # Alias' G1 sections under Arc (Chord) and Build Theoretical, as with one surface per side
            sec = {"G1_TANGENT": "G1_TANGENT_ARC", "G1_CIRCULAR": "G1_CIRCULAR_ARC"}.get(sec, sec)
            kind = ("THEO_" if theo else "") + self.chordal_type
        elif vs not in BALL_SECTIONS and self.variable_specify == "CENTER":
            kind = "CENTER"
        if constant:
            radii = [[0.0, self.chord_distance], [1.0, self.chord_distance]]
        else:
            radii = [[0.0, self.radius]] + self._mids(context) + [[1.0, self.end_radius]]
        opts = {"section": sec, "radius": radii[0][1], "center": False, "form": self._shape(vs),
                "surface_type": self.surface_type,
                "degree_along": self.u_degree if ex else 5, "degree_across": self._across(vs) if ex else 0,
                "spans_along": self.spans if ex and self.uniform else 0,
                "max_spans": self._most() if ex else 24, **self.flow_keys(), "radii": radii}
        if kind:
            opts["kind"] = kind
        if constant:
            opts["constant"] = True
        if chord and self.use_min_radius and vs in FORM_SECTIONS:   # one Form Factor for the whole set (fillet_sets_call)
            opts["min_radius"] = self.min_radius
            _sets_note["note"] = None
        cr = crown_spec(self) if vs == "G0_CHAMFER" and not chord else None
        if cr:
            opts["crown"] = cr
        res = make_fillet_sets(self, context, A, B, opts, self.flip_a, self.flip_b, trim)
        note = _sets_note["note"] if opts.get("min_radius") else None
        if res == {'FINISHED'} and note and (abs(note[0] - opts["form"]) > 1e-9 or not note[2]):
            from .units import mm_per_unit
            mm = mm_per_unit()
            self.report({'INFO'} if note[2] else {'WARNING'},
                        f"Surface Fillet: Required Form Factor {note[0]:.3f} (set {opts['form']:.3g}) for the Minimum Radius "
                        f"{self.min_radius * mm:.3g} mm" if note[2] else
                        f"Surface Fillet: Minimum Radius {self.min_radius * mm:.3g} mm not reached with Form Factor up to 2: "
                        f"smallest radius {note[1] * mm:.3g} mm (Form Factor {note[0]:.3g}); a larger width helps")
        fil = context.view_layer.objects.active
        if res == {'FINISHED'} and fil is not None and not constant and (self.options.is_invoke or self.options.is_repeat):
            from .filletradius import start_later      # Alias: the radius manipulators along the fillet
            start_later(fil.name)
        return res


def held(spec):
    """{within} for the core: the position tolerance (scene units) this fillet is held to, noted when it was made; {}: a history from
    before (its own tolerance alone, a thousandth of the radius: over 10 mm wider than Alias' 0.01 mm)."""
    return {"within": spec["within"]} if spec.get("within") else {}


def other_side(names, asked, used):
    """What a fillet tool says when the ball fits only on other sides than the asked ones; "" when they are the asked ones."""
    names = [n for n, a, u in zip(names, asked, used) if a != u]
    if not names:
        return ""
    one = len(names) == 1
    return (f"the ball does not fit on th{'is side' if one else 'ese sides'} of {' and '.join(names)}; built on the other side{'' if one else 's'}")


def fillet_sets_call(sc, spec, surfs):
    """All pieces of a set fillet [(surface, chain, contacts)] for a FILLETSET spec (surfs: set A then set B). With "min_radius"
    (Variable Arc (Chord), Use Minimum Radius) the Form Factor is raised as with one surface per side (`min_radius_form`), one
    Form Factor for all pieces, so that the smallest radius across all of them keeps the Minimum Radius (`_sets_note`)."""
    na = len(spec["set_a"])
    plain = spec
    if spec.get("single"):                    # Single Span: the strips its patches are fitted to
        from .singlespan import strips_spec
        spec = strips_spec(spec)
    # trims of the inputs (as they were before the fillet trimmed them): the fillet runs to the trimmed edges
    loops = [[[tuple(q[:2]) for q in lp] for lp in lps] for lps in set_input_loops(spec)]
    from .filletkink import Parts                   # (an input with a sharp ridge: its smooth parts)
    P = Parts(sc, surfs, na, spec["sides_a"], spec["sides_b"], loops)

    def build(fm, spec=spec):
        return P.back(sc.surface_fillet_sets(*P.surfs, *P.sides, spec["section"],
                                      spec["radius"], spec["center"], fm, spec["degree_along"],
                                      spec["degree_across"], spec["spans_along"], spec["max_spans"], spec.get("tol", 0.0),
                                      spec["surface_type"], *P.loops, for_core(spec),
                                      **({"radii": [tuple(x) for x in spec["radii"]]} if spec.get("radii") else {}),
                                      **({"kind": spec["kind"]} if spec.get("radii") and spec.get("kind") else {}), **held(spec)))
    if not (spec.get("min_radius") and spec.get("radii") and spec["section"].startswith(FORM_SECTIONS)):
        return build(spec["form"])
    res, used, r, reached = min_radius_form(sc, lambda fm: (build(fm, plain),), spec["form"], spec["min_radius"],
                                            measure=lambda res: min(section_min_radius(sc, p[0]) for p in res[0]))
    _sets_note["note"] = (used, r, reached)
    return build(used) if spec is not plain else res[0]


_sets_note = {"note": None}       # the last set fillet's Minimum Radius search: (Form Factor used, smallest radius, reached)


def set_input_loops(spec):
    """Trim loops of every input of a set fillet (empty list: untrimmed). A fillet that trimmed its inputs
    records all of them from before (since v0.103.0); one made before kept only the inputs it touched
    and ignored trims, so an input missing there counts as untrimmed."""
    rt = spec.get("retrim")
    out = []
    for k, name in enumerate(spec["surfaces"]):
        if rt is not None and name not in rt:
            out.append([])
        else:
            out.append(input_loops(spec, k) or [])
    return out


_sets_cache = {"key": None, "res": None, "notes": {}}       # notes: what a piece's report says (Single Span)


def _fillet_sets_cached(sc, spec, surfs):
    """The pieces share one computation (creation and history update every piece one after another)."""
    base = {k: v for k, v in spec.items() if k not in {"piece", "retrim", "retrim_sides", "retrim_at"}}
    key = json.dumps(base, sort_keys=True) + repr(surfs) + json.dumps(set_input_loops(spec))
    if _sets_cache["key"] != key:
        (res, note), notes = noted(sc, spec, lambda: fillet_sets_call(sc, spec, surfs)), {}
        if spec.get("single"):
            from .singlespan import for_spec
            from .units import mm_per_unit
            res, notes = for_spec(sc, spec, surfs, res, mm_per_unit())
        if note:
            notes = {**notes, **{k: "; ".join(x for x in (notes.get(k), note) if x) for k in {0, len(res) - 1}}}
        _sets_cache.update(key=key, res=res, notes=notes)
    return _sets_cache["res"]


def set_contacts(spec, res, k):
    """Contact polylines of piece k's inputs: for each, the whole contact along the chain (uv)."""
    names = list(spec["set_a"]) + list(spec["set_b"])
    na = len(spec["set_a"])
    chain = res[k][1]
    mine = {(on_a, i) for on_a, i, _uv in res[k][2]}
    if not mine:                              # a later Bezier part of a pair: the first part trims
        return {}
    out = {}
    for _f, ch, contacts in res:
        if ch != chain:
            continue
        for on_a, i, uv in contacts:
            if (on_a, i) not in mine:
                continue
            name = names[i if on_a else na + i]
            line = out.setdefault(name, [])
            uv = [tuple(p) for p in uv]
            if line and np.hypot(line[-1][0] - uv[0][0], line[-1][1] - uv[0][1]) < 1e-9:
                uv = uv[1:]
            line.extend(uv)
    return out


def sync_set_pieces(o, spec):
    """History of a set fillet whose chain crosses another number of surfaces now (an input moved, so that a surface no longer
    touches the ball or another one does, or a joint came or went): the fillet's surfaces there are now are matched to the old
    ones by the nearness of their middles, so a surface that goes on keeps its name; missing ones are made beside the others
    (with the tool's record, so Query Edit opens them with the rest), surplus ones are deleted, and inputs that no surface
    touches any more get their trims from before the fillet back. Done once per history run for all surfaces of the fillet (by
    the first one built again). Returns the spec of `o` (its piece number may have changed), None when `o` was deleted.
    Plain geometry, not compared with Alias."""
    from . import rebuild_display, sc
    from .filletradius import _run_of, set_pieces
    from .importing import TRIM_KEY
    skip = {"piece", "retrim", "retrim_sides", "open_cut"}
    key = json.dumps([_run_of(o), {k: v for k, v in spec.items() if k not in skip}], sort_keys=True)
    done = _running.setdefault("sets", set()) if _running is not None else set()
    if key in done:
        return spec
    done.add(key)
    obs = set_pieces(spec, o)
    if o not in obs:
        obs.append(o)
    try:
        res = _fillet_sets_cached(sc, spec, [surface_world(n) for n in spec["surfaces"]])
    except ValueError:
        return spec                               # (its rebuild reports why)
    n = len(res)
    if not n or n == len(obs):
        return spec

    def middle(F):
        return np.asarray(sc.surface_eval(F, [(0.5 * (F[2][0] + F[2][-1]), 0.5 * (F[3][0] + F[3][-1]))])[0][0], dtype=np.float64)
    inputs = {nm: surface_world(nm) for nm in spec["surfaces"]}
    names = list(spec["set_a"]) + list(spec["set_b"])
    na = len(spec["set_a"])

    def touches(F):
        """The inputs an old surface (U along, V across) still lies on along its edges across (those that did not move)."""
        P = np.asarray(F[6], dtype=np.float64)
        tol = 1e-5 * float(np.linalg.norm(P.max(axis=0) - P.min(axis=0)))
        out = set()
        for e in (F[3][0], F[3][-1]):
            pts = sc.surface_eval(F, [(F[2][0] + t * (F[2][-1] - F[2][0]), e) for t in (0.25, 0.5, 0.75)])[0]
            for nm, S in inputs.items():
                if any(sc.surface_closest(S, tuple(p))[2] < tol for p in pts):
                    out.add(nm)
        return out
    olds = {ob.name: (middle(surface_world(ob.name)), touches(surface_world(ob.name)), json.loads(ob[BUILD_KEY]).get("piece", 0))
            for ob in obs}
    news = [(middle(r[0]), {names[i if on_a else na + i] for on_a, i, _uv in r[2]}) for r in res]
    # the same inputs touched first, then the same place along the chain, then the nearest middles
    pairs = sorted((-len(t & u), abs(j - k), float(np.linalg.norm(p - q)), name, k) for name, (p, t, j) in olds.items()
                   for k, (q, u) in enumerate(news))
    piece_of = {}
    for _same, _place, _d, name, k in pairs:
        if name not in piece_of and k not in piece_of.values():
            piece_of[name] = k
    kept = sorted((ob for ob in obs if ob.name in piece_of), key=lambda ob: piece_of[ob.name])
    first, mine = kept[0], piece_of.get(o.name)
    for ob in kept:
        sp = json.loads(ob[BUILD_KEY])
        if sp.get("piece") != piece_of[ob.name]:
            ob[BUILD_KEY] = json.dumps({**sp, "piece": piece_of[ob.name]})
    rec = json.loads(first["sc_tool"]) if "sc_tool" in first else None
    last_i = max([json.loads(ob["sc_tool"]).get("i", 0) for ob in kept if "sc_tool" in ob] or [0])
    name, collections, meta = first.name, list(first.users_collection), first.get("sc_metadata")
    for ob in [ob for ob in obs if ob.name not in piece_of]:
        for ch in list(ob.children):
            bpy.data.objects.remove(ch, do_unlink=True)
        bpy.data.objects.remove(ob, do_unlink=True)
    for k in sorted(set(range(n)) - set(piece_of.values())):
        ob = make_or_update(None, {**spec, "piece": k}, name, collections)
        if rec is not None:
            last_i += 1
            ob["sc_tool"] = json.dumps({**rec, "i": last_i})
        if meta:
            ob["sc_metadata"] = meta
        if _running is not None:
            _running["plan"].add(ob.name)
        contacts = set_contacts(spec, res, k) if spec.get("retrim") else None
        if contacts:
            retrim_inputs(ob, spec["retrim"], contacts)
    if spec.get("retrim"):                        # inputs the fillet no longer touches: their trims from before it
        touched = set().union(*(set_contacts(spec, res, k).keys() for k in range(n)))
        for t, loops in spec["retrim"].items():
            T = object_named(t)
            if T is None or t in touched:
                continue
            if loops:
                T[TRIM_KEY] = json.dumps({"loops": loops})
            elif TRIM_KEY in T:
                del T[TRIM_KEY]
            rebuild_display(T)
            if spec.get("retrim_at") is not None:
                from .trimorder import after_cut
                after_cut([t], spec["retrim_at"])
    return None if mine is None else {**spec, "piece": mine}


def make_fillet_sets(self, context, A, B, opts, flip_a, flip_b, trim):
    """Surface Fillet between the surface sets A and B (any number on each side)."""
    from . import sc
    SA, SB = [surface_world(o.name) for o in A], [surface_world(o.name) for o in B]
    sa = [(-1.0 if flip_a else 1.0) * _side_toward_set(sc, S, SB) for S in SA]
    sb = [(-1.0 if flip_b else 1.0) * _side_toward_set(sc, S, SA) for S in SB]
    spec = {"tool": "FILLETSET", "curves": [], "surfaces": [o.name for o in A + B],
            "set_a": [o.name for o in A], "set_b": [o.name for o in B], "within": filletcheck.position(context.scene), **opts}
    if self.single_span:
        from .singlespan import options
        spec["single"] = options(self, context.scene)
    res, err = None, ""
    opened = _open_old_set_cuts(sc, spec, SA + SB, sa, sb)
    for fa, fb in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
        spec["sides_a"], spec["sides_b"] = [fa * x for x in sa], [fb * x for x in sb]
        try:
            res = _fillet_sets_cached(sc, spec, SA + SB)
            self.side_note = other_side(("set 1", "set 2"), (1, 1), (fa, fb))
            break
        except ValueError as e:
            err = str(e)
    if res is None:
        self.report({'WARNING'}, f"Surface Fillet: {err}")
        return {'CANCELLED'}
    groups = [[A[0], k] for k in range(len(res))]
    ret = self.run(context, lambda g: {**spec, "piece": g[1]}, "fillet", groups)
    if ret != {'FINISHED'}:
        return ret
    if spec.get("single"):
        note = _sets_cache["notes"]
        self.report({'WARNING'} if len(note) > 1 else {'INFO'}, f"Surface Fillet: {note[-1]}")
    made = list(context.selected_objects)
    made = [o for o in made if BUILD_KEY in o and json.loads(o[BUILD_KEY]).get("tool") == "FILLETSET"]
    if trim == "COS":
        contact_curves(context, made)
    elif trim:
        from .surfedit import trim_with_uv
        by_name = {o.name: o for o in A + B}
        cuts, at = {}, retrim_stamp()          # input -> (contact, a point of a fillet touching it)
        for o in made:
            if opened:                         # the inputs' old cuts opened for good: they are trimmed at once
                _write_opened(o, A + B, opened)
            k = json.loads(o[BUILD_KEY])["piece"]
            touched = set_contacts(spec, res, k)
            record_retrim(o, A + B, at)            # all inputs: the set is computed from all of them
            F = surface_world(o.name)
            mid = sc.surface_eval(F, [(0.5 * (F[2][0] + F[2][-1]), 0.5 * (F[3][0] + F[3][-1]))])[0][0]
            for n, uv in touched.items():
                cuts.setdefault(n, (uv, mid))
        for n, (uv, mid) in cuts.items():
            o = by_name[n]
            S = surface_world(o.name)
            from .filletcut import goes_at
            trim_with_uv(o, uv, goes_at(sc, o, S, uv, mid), keep_click=False)
    return ret


def _open_old_set_cuts(sc, spec, surfs, sa, sb):
    """_open_old_cuts for a set fillet: the inputs' trim edges along the contact lines of the set fillet built on the
    untrimmed inputs."""
    from .filletcut import reopen, width
    loops = set_input_loops(spec)
    if not any(loops):
        return {}
    names, na = spec["surfaces"], len(spec["set_a"])
    free = {**spec, "retrim": {n: None for n in names}}
    for fa, fb in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
        free["sides_a"], free["sides_b"] = [fa * x for x in sa], [fb * x for x in sb]
        try:
            res = fillet_sets_call(sc, free, surfs)
        except ValueError:
            continue
        opened = {}
        for _f, _chain, contacts in res:
            a = [(i, uv) for on_a, i, uv in contacts if on_a]
            b = [(na + i, uv) for on_a, i, uv in contacts if not on_a]
            if not a or not b:
                continue
            reach = width(sc, surfs[a[0][0]], a[0][1], surfs[b[0][0]], b[0][1])
            for k, uv in a + b:
                lp = opened.get(names[k]) or loops[k]
                new = reopen(sc, surfs[k], lp, uv, reach) if lp else None
                if new is not None:
                    opened[names[k]] = new
        if opened:
            spec["open_cut"] = opened
        return opened
    return {}


def trim_choice(op, plain=True):
    """A fillet tool's Trim Type: True (Automatic), "COS" or False. Its option `trim` is the switch of older versions (scripts,
    objects opened by Query Edit): another value than the default `plain` is taken over into Trim Type."""
    if op.trim != plain:
        op.trim_type, op.trim = "AUTOMATIC" if op.trim else "OFF", plain
    return {"AUTOMATIC": True, "COS": "COS", "OFF": False}[op.trim_type]


def contact_pieces(spec, name):
    """The contact line of a fillet (its history) on the surface `name`: [(points, uv)], cut at the seam of a closed one."""
    from . import sc
    from .surfedit import seam_pieces
    found = _compute(spec)[3] or {}
    if "_cuts" in found:                                             # a chain of curves (chainrun.py): its lines on this surface
        S, out = surface_world(name), []
        for c in found["_cuts"].get(name, ()):
            uv = [tuple(map(float, q[:2])) for q in c[0]]
            out += seam_pieces(S, sc.surface_eval(S, uv)[0], uv)
        return out
    uv = [tuple(map(float, q[:2])) for q in found.get(name, ())]
    if len(uv) < 2:
        raise ValueError(f"no contact line on {name}")
    if spec["tool"] == "BRIDGEFILLET" and spec.get("range"):         # Modify range: the fillet's part only
        a, b = spec["range"]
        at = np.linspace(0.0, 1.0, len(uv))
        ts = [a, *(t for t in at if a < t < b), b]
        uv = list(zip(*(map(float, np.interp(ts, at, c)) for c in np.array(uv).T)))
    S = surface_world(name)
    return seam_pieces(S, sc.surface_eval(S, uv)[0], uv)


def contact_curves(context, fillets, what="fillet"):
    """Trim Type Curves on Surface: the fillets' contact lines as curves on the surfaces, one for each surface; they follow
    the fillet (history "FILLETCOS"; whether Alias' do was not compared)."""
    from .surfedit import _make_cos
    made, done, active = [], set(), context.view_layer.objects.active
    for fil in fillets:
        spec = json.loads(fil[BUILD_KEY])
        spec["cos"] = True
        fil[BUILD_KEY] = json.dumps(spec)
        found = _compute(spec)[3] or {}
        for name in [n for n in found.get("_cuts", found) if n not in done]:
            done.add(name)
            for i, (pts, uv) in enumerate(contact_pieces(spec, name)):
                c = _make_cos(context, f"{name} {what} contact", pts, uv, bpy.data.objects[name])
                c[BUILD_KEY] = json.dumps({"tool": "FILLETCOS", "curves": [], "surfaces": [fil.name, name], "piece": name, "part": i})
                made.append(c)
    context.view_layer.objects.active = active
    return made


def update_contact_curve(ob, spec):
    """History of a fillet's contact curve on surface."""
    from .curveedit import replace_curve
    from .surfedit import COS_KEY, cos_fit
    fil = object_named(spec["surfaces"][0])
    if fil is None or BUILD_KEY not in fil or spec["surfaces"][1] not in bpy.data.objects:
        raise ValueError("the fillet or the surface is missing")
    pieces = contact_pieces(json.loads(fil[BUILD_KEY]), spec["surfaces"][1])
    if spec["part"] >= len(pieces):
        raise ValueError("the contact line has fewer pieces now")
    pts, uv = pieces[spec["part"]]
    replace_curve(ob, cos_fit(pts, max(float(getattr(bpy.context.scene, "surfcore_tol_position", 1e-5)), 1e-9)))
    ob[COS_KEY] = json.dumps({"surface": spec["surfaces"][1], "uv": [list(p) for p in uv]})


FORM_SECTIONS = ("G1_TANGENT", "G2_CURVATURE", "G3_CURVATURE")


def section_min_radius(sc, f):
    """Smallest radius of curvature across a fillet (raw core result: transposed so that V runs across)."""
    F = _transposed(f)
    ku, kv = F[2], F[3]
    uvs = [(u, v) for u in np.linspace(ku[F[0]], ku[-F[0] - 1], 9) for v in np.linspace(kv[F[1]], kv[-F[1] - 1], 81)]
    return 1.0 / max(max(abs(x) for x in sc.surface_curvature(F, uvs, "V")), 1e-300)


def min_radius_form(sc, build, form, rmin, step=0.05, measure=None):
    """Alias' Use Minimum Radius: the smallest Form Factor from `form` up to 2 whose section stays at or
    above rmin (bisected); if none does, the form in that range with the largest smallest radius.
    build(form) -> (fillet, ...); measure(result) -> its smallest radius (default: across the fillet).
    Returns (result, form used, smallest radius, reached)."""
    if measure is None:
        def measure(res):
            return section_min_radius(sc, res[0])
    res = build(form)
    r = measure(res)
    if r >= rmin:
        return res, form, r, True
    best = (r, form, res)
    lo = form
    for fm in [float(x) for x in np.arange(form + step, 2.0, step)] + [2.0]:
        res = build(fm)
        r = measure(res)
        if r >= rmin:
            hi, hres, hr = fm, res, r
            for _i in range(6):
                mid = 0.5 * (lo + hi)
                mres = build(mid)
                mr = measure(mres)
                if mr >= rmin:
                    hi, hres, hr = mid, mres, mr
                else:
                    lo = mid
            return hres, hi, hr, True
        if r > best[0]:
            best = (r, fm, res)
        lo = fm
    return best[2], best[1], best[0], False


def bridge_past(sc, F, B, r):
    """Where the Bridge Fillet F (U along) runs on past the borders of its middle surface B, not touching it there: the words for it, "" when it does
    not (up to a tenth of the radius `r` is let pass)."""
    n, across = 41, np.linspace(0.2, 0.8, 13)
    us = np.linspace(F[2][F[0]], F[2][-F[0] - 1], n)
    v0, v1 = F[3][F[1]], F[3][-F[1] - 1]
    P = np.array(sc.surface_eval(F, [(float(u), float(v0 + (v1 - v0) * x)) for u in us for x in across])[0]).reshape(n, len(across), 3)
    steps = np.linalg.norm(np.diff(P[:, 6], axis=0), axis=1)
    off = np.array([min(sc.surface_closest(B, tuple(map(float, p)))[2] for p in row) > 0.02 * r for row in P])
    length = float((steps * 0.5 * (off[1:].astype(float) + off[:-1])).sum())
    return f"about {length * 1000 * _unit_m():.2g} mm of it run past" if length > 0.1 * r else ""


def fillet_call(sc, A, B, spec, sa, sb, notes=None):
    """`_fillet_call`, and what Flow Control did with its ends (filletflow.noted) in `notes`."""
    res, note = noted(sc, spec, lambda: _fillet_call(sc, A, B, spec, sa, sb, notes))
    if note and notes is not None:
        notes.append(note)
    return res


def _fillet_call(sc, A, B, spec, sa, sb, notes=None):
    """The fillet for a FILLET spec: constant (G1 Tangent / G1 Circular) or, with "end_radius",
    variable from "radius" at the start edge to "end_radius" at the end (circular sections); with
    "width" ("CHORD" / "TANGENT", Alias' Construction Type Arc (Chord)) "radius" is the width and the
    radius follows at every station; there "min_radius" (Alias' Use Minimum Radius) raises the Form Factor
    until the section keeps that radius (notes gets a line when it does or cannot). With "theoretical"
    ("CHORD" / "TANGENT", Alias' Build Theoretical) the contacts are measured from the surfaces' intersection
    (theofillet.py)."""
    ends = core_args(spec, lambda n: input_loops(spec, n))      # Flow Control; {}: a history from before it
    if spec.get("theoretical"):
        from .theofillet import fillet_theoretical
        return fillet_theoretical(sc, A, B, spec, sa, sb, ends)
    ends.update(held(spec))
    if spec.get("width"):
        sec = spec.get("section", "G1_CIRCULAR")
        # Alias' G1 sections under Arc (Chord) (alias_check/FILLET_THEO_2027.md): the cubic circle raised to degree 5
        # (Circular), its polygon with the arms set by the Form Factor (Tangent)
        sec = {"G1_TANGENT": "G1_TANGENT_ARC", "G1_CIRCULAR": "G1_CIRCULAR_ARC"}.get(sec, sec)

        def build(fm):
            if spec.get("end_radius"):          # Variable: the widths along the fillet (plain geometry, not compared with Alias)
                return sc.surface_fillet_variable(A, B, spec["radius"], spec["end_radius"], sa, sb,
                                                  [tuple(m) for m in spec.get("mids", [])], **ends, section=sec, form=fm,
                                                  kind=spec["width"])
            return sc.surface_fillet_width(A, B, spec["radius"], spec["width"], sa, sb, sec, fm, **ends)
        form = spec.get("form", 0.5)
        if spec.get("min_radius") and sec.startswith(FORM_SECTIONS):
            from .units import mm_per_unit
            res, used, r, reached = min_radius_form(sc, build, form, spec["min_radius"])
            if notes is not None and (abs(used - form) > 1e-9 or not reached):
                mm = mm_per_unit()
                notes.append(f"Required Form Factor {used:.3f} (set {form:.3g}) for the Minimum Radius "
                             f"{spec['min_radius'] * mm:.3g} mm" if reached else
                             f"Minimum Radius {spec['min_radius'] * mm:.3g} mm not reached with Form Factor up to 2: "
                             f"smallest radius {r * mm:.3g} mm (Form Factor {used:.3g}); a larger width helps")
        else:
            res = build(form)
        return res[0], res[1], res[2]
    if spec.get("end_radius"):
        mids = [tuple(m) for m in spec.get("mids", [])]
        sec = spec.get("section", "G1_CIRCULAR")
        more = {}
        if spec.get("kind"):                                        # Center Radius: the radii are the sections' middle radii
            more["kind"] = spec["kind"]
        if spec.get("explicit"):                                    # Explicit Control: fitted again as the sets' fillet
            more["explicit"] = tuple(int(x) for x in spec["explicit"])
        if sec != "G1_CIRCULAR" or more:                            # another section along the variable radius
            ends = {**ends, "section": sec, "form": spec.get("form", 0.5), **more}
        return sc.surface_fillet_variable(A, B, spec["radius"], spec["end_radius"], sa, sb, mids, **ends)
    if spec.get("ball") and spec.get("section") in ("G1_TANGENT", "G2_CURVATURE"):       # Round (since 2026-12-27): Radius is the ball's for them too
        return sc.surface_fillet_variable(A, B, spec["radius"], spec["radius"], sa, sb, [], **{**ends, "section": spec["section"],
                                                                                              "form": spec.get("form", 0.5), "kind": "BALL"})
    return sc.surface_fillet(A, B, spec["radius"], sa, sb, spec.get("section", "G1_CIRCULAR"), spec.get("form", 0.5), **ends)


def input_loops(spec, k):
    """Trim loops of input k of a fillet as they were before the fillet trimmed it (recorded for history),
    or its current loops; None when it is not trimmed."""
    from .importing import TRIM_KEY
    name = spec["surfaces"][k]
    rt = spec.get("retrim")
    if rt is not None and name in rt:
        return rt[name]
    oc = spec.get("open_cut")                   # an old fillet's cut along the contact, opened (filletcut.py)
    if oc and name in oc:
        return oc[name]
    o = object_named(name)
    return json.loads(o[TRIM_KEY])["loops"] if o is not None and TRIM_KEY in o else None


def clip_to_trims(sc, f, ua, ub, loops_a, loops_b):
    """A fillet between trimmed surfaces ends where both contact lines have left their surfaces' trimmed
    regions (Alias 2027.1: the fillet runs as far as either surface's trimmed region reaches: between walls
    trimmed at z 10 and z 15 it starts at z 10; between a floor trimmed at x 190 and an untrimmed wall it
    runs to the wall's end, alias_check/BALL_CORNER_2027.md). The fillet (along its v before the transposition, the
    contact points evenly along it) is cut to the run of stations inside either trim that holds the most
    stations, the ends found by bisection on the contact lines; the contact lines are cut the same way."""
    if not loops_a and not loops_b:
        return f, ua, ub
    from .importing import _inside
    La = [[tuple(q[:2]) for q in lp] for lp in loops_a] if loops_a else None
    Lb = [[tuple(q[:2]) for q in lp] for lp in loops_b] if loops_b else None
    A, B = np.asarray(ua, dtype=np.float64), np.asarray(ub, dtype=np.float64)
    n = len(A)

    def at(P, t):                                # contact uv at fillet position t (0..1), linear between stations
        x = t * (n - 1)
        k = min(int(x), n - 2)
        return tuple(P[k] + (x - k) * (P[k + 1] - P[k]))

    def ok(t):
        return (La is None or _inside(at(A, t), La)) or (Lb is None or _inside(at(B, t), Lb))
    flags = [ok(k / (n - 1)) for k in range(n)]
    if all(flags):
        return f, ua, ub
    runs, start = [], None
    for k, fl in enumerate(flags + [False]):
        if fl and start is None:
            start = k
        elif not fl and start is not None:
            runs.append((start, k - 1))
            start = None
    if not runs:
        raise ValueError("the fillet lies outside the trimmed surfaces")
    a, b = max(runs, key=lambda r: r[1] - r[0])

    def edge(t_in, t_out):
        for _ in range(40):
            m = 0.5 * (t_in + t_out)
            if ok(m):
                t_in = m
            else:
                t_out = m
        return t_in
    t0 = 0.0 if a == 0 else edge(a / (n - 1), (a - 1) / (n - 1))
    t1 = 1.0 if b == n - 1 else edge(b / (n - 1), (b + 1) / (n - 1))
    # an end station lying on the trim boundary (e.g. the walls' common top edge) counts as outside: an end
    # within 1e-6 of the fillet's end is the end (a split there left a piece without spans, v0.212.0)
    t0 = 0.0 if t0 < 1e-6 else t0
    t1 = 1.0 if t1 > 1.0 - 1e-6 else t1
    if t0 == 0.0 and t1 == 1.0:
        return f, ua, ub
    if t1 - t0 < 1e-6:
        raise ValueError("the fillet lies outside the trimmed surfaces")
    g = f
    if t1 < 1.0:
        g = sc.surface_split(g, "v", t1)[0]
    if t0 > 0.0:
        g = sc.surface_split(g, "v", t0 / t1)[1]
    du, dv, ku, kv, nu, nv, pts, w = g          # the piece keeps its sub-range: back to 0 .. 1 (as every fillet)
    norm = lambda K: [(x - K[0]) / ((K[-1] - K[0]) or 1.0) for x in K]
    g = (du, dv, norm(list(ku)), norm(list(kv)), nu, nv, pts, w)
    ts = np.linspace(t0, t1, max(n, 9))
    return g, [at(A, t) for t in ts], [at(B, t) for t in ts]


def make_fillet(self, context, ss, section, r, form, flip_a, flip_b, trim, extra=None):
    """Fillet between surfaces ss[0], ss[1] (Surface Fillet and Round): the operator `self` runs it."""
    if True:
        from . import sc
        A, B = surface_world(ss[0].name), surface_world(ss[1].name)
        # as Alias: the fillet goes into the corner between the larger parts of the two surfaces
        sa0, sb0 = _side_toward_most(sc, A, B), _side_toward_most(sc, B, A)
        spec = {"tool": "FILLET", "curves": [], "surfaces": [ss[0].name, ss[1].name], "radius": r,
                "section": section, "form": form,
                "side_a": -sa0 if flip_a else sa0, "side_b": -sb0 if flip_b else sb0,
                "within": filletcheck.position(context.scene), **(extra or {})}
        opened = _open_old_cuts(sc, A, B, ss, spec)
        # the ball must fit on the chosen sides; when it does not, take the first side pair where it does
        found = None
        for sa, sb in ((spec["side_a"], spec["side_b"]), (-spec["side_a"], spec["side_b"]),
                       (spec["side_a"], -spec["side_b"]), (-spec["side_a"], -spec["side_b"])):
            try:
                found = fillet_call(sc, A, B, {**spec, "min_radius": 0}, sa, sb)    # the sides only: no search
                if not spec.get("flow"):
                    found = clip_to_trims(sc, *found, input_loops(spec, 0), input_loops(spec, 1))
            except ValueError:
                continue
            rnd = self.bl_idname.endswith("round")               # (Round has no sets: the surfaces' names)
            self.side_note = other_side([o.name for o in ss] if rnd else ("set 1", "set 2"), (spec["side_a"], spec["side_b"]), (sa, sb))
            spec["side_a"], spec["side_b"] = sa, sb
            break
        res = self.run(context, lambda g: spec, "fillet", [ss])
        if res == {'FINISHED'} and trim == "COS":
            contact_curves(context, [context.view_layer.objects.active], "round" if self.bl_idname.endswith("round") else "fillet")
        elif res == {'FINISHED'} and trim and found is not None:
            from .surfedit import trim_with_uv
            _f, ua, ub = found
            fil = context.view_layer.objects.active
            if opened:                          # the inputs' old cuts opened for good: they are trimmed at once
                _write_opened(fil, ss[:2], opened)
            record_retrim(fil, ss[:2])
            centre = np.array(sc.surface_eval(surface_world(fil.name), [(0.5, 0.5)])[0][0])
            for o, uv in ((ss[0], ua), (ss[1], ub)):
                # keep the side away from the fillet's middle
                from .filletcut import goes_at
                S = surface_world(o.name)
                trim_with_uv(o, uv, goes_at(sc, o, S, uv, centre), keep_click=False)
        return res


def _open_old_cuts(sc, A, B, ss, spec):
    """Inputs still trimmed on an earlier fillet's contact lines (filletcut.py): the run of their trim edge along the new
    fillet's contact lines opened to just beyond them, kept in spec["open_cut"]; {} when nothing is opened."""
    from .filletcut import reopen, width
    loops = [input_loops(spec, 0), input_loops(spec, 1)]
    if not any(loops):
        return {}
    free = {**spec, "min_radius": 0, "retrim": {n: None for n in spec["surfaces"][:2]}}
    for sa, sb in ((spec["side_a"], spec["side_b"]), (-spec["side_a"], spec["side_b"]),
                   (spec["side_a"], -spec["side_b"]), (-spec["side_a"], -spec["side_b"])):
        try:
            _f, ua, ub = fillet_call(sc, A, B, free, sa, sb)
        except ValueError:
            continue
        reach = width(sc, A, ua, B, ub)
        opened = {}
        for o, S, lp, uv in ((ss[0], A, loops[0], ua), (ss[1], B, loops[1], ub)):
            new = reopen(sc, S, lp, uv, reach) if lp else None
            if new is not None:
                opened[o.name] = new
        if opened:
            spec["open_cut"] = opened
        return opened
    return {}


def _write_opened(fil, inputs, opened):
    """Trim Automatic: the opened loops become the inputs' own (the fillet trims them right after); the history forgets them."""
    from . import rebuild_display
    from .importing import TRIM_KEY
    for o in inputs:
        if o.name in opened:
            o[TRIM_KEY] = json.dumps({"loops": opened[o.name]})
            rebuild_display(o)
    spec = json.loads(fil[BUILD_KEY])
    spec.pop("open_cut", None)
    fil[BUILD_KEY] = json.dumps(spec)


def _unit_m():
    """Metres per Blender unit of the scene."""
    try:
        return float(bpy.context.scene.unit_settings.scale_length) or 1.0
    except AttributeError:
        return 1.0


BRIDGE_ENDS = [("DEFAULT", "Default", "Where the first of the three surfaces ends"),
               ("EXTEND", "Extend", "Where the last of the two walls ends, the other surfaces carried on for it")]


class SURFCORE_OT_bridge_fillet(_CurveTool, bpy.types.Operator):
    """Bridge Fillet (Alias): a circular fillet tangent to three surfaces, e.g. the full round on top of a rib
    (pick the first wall, the top, the other wall); its radius follows from the surfaces"""
    bl_idname = "surfcore.bridge_fillet"
    bl_label = "Bridge Fillet"
    flip_a: bpy.props.BoolProperty(name="Flip side 1", default=False)
    flip_b: bpy.props.BoolProperty(name="Flip side 2", default=False)
    flip_c: bpy.props.BoolProperty(name="Flip side 3", default=False)
    trim_type: EnumProperty(name="Trim Type", items=TRIM_TYPE_ITEMS, default="OFF",             # Alias: off
                            description="The first and the third surface at their contact lines")
    trim: bpy.props.BoolProperty(name="Trim", default=False, options={'HIDDEN', 'SKIP_SAVE'})   # (older scripts: trim_choice)
    explicit: bpy.props.BoolProperty(name="Explicit Control", default=False,
                                     description="Set the fillet's degrees and the most spans along (Alias: off)")
    u_degree: bpy.props.IntProperty(name="(Length) U Degree", default=5, min=1, max=9)
    v_degree: bpy.props.IntProperty(name="(Section) V Degree", default=5, min=5, max=9)
    max_spans: bpy.props.IntProperty(name="Maximum Spans", default=100, min=1, max=100)
    flow_start: EnumProperty(name="Start", items=BRIDGE_ENDS, default="DEFAULT", description="Where the fillet starts")
    flow_end: EnumProperty(name="End", items=BRIDGE_ENDS, default="DEFAULT", description="Where the fillet ends")
    modify_range: bpy.props.BoolProperty(name="Modify range", default=False,
                                         description="Build the fillet over part of its length only (Alias: off)")
    range_start: bpy.props.FloatProperty(name="Start", default=0.0, min=0.0, max=1.0,
                                         description="Fraction of the fillet's length")
    range_end: bpy.props.FloatProperty(name="End", default=1.0, min=0.0, max=1.0,
                                       description="Fraction of the fillet's length")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def draw(self, context):
        col = self.layout.column()
        for p in ("flip_a", "flip_b", "flip_c", "explicit"):
            col.prop(self, p)
        if self.explicit:
            box = col.box()
            box.label(text="Explicit Control Options")
            for p in ("u_degree", "v_degree", "max_spans"):
                box.prop(self, p)
        box = col.box()
        box.label(text="Flow Control")
        box.prop(self, "flow_start")
        box.prop(self, "flow_end")
        box.prop(self, "modify_range")
        if self.modify_range:
            box.prop(self, "range_start")
            box.prop(self, "range_end")
        col.prop(self, "trim_type")

    def execute(self, context):
        from . import sc
        ss = _input_surfaces(context)
        if len(ss) != 3:
            self.report({'INFO'}, "Bridge Fillet: pick three surfaces (wall, top, other wall)")
            return {'CANCELLED'}
        A, B, C = (surface_world(o.name) for o in ss)
        sides = [_side_toward_most(sc, A, C), _side_toward_most(sc, B, A), _side_toward_most(sc, C, A)]
        sides = [-x if f else x for x, f in zip(sides, (self.flip_a, self.flip_b, self.flip_c))]
        found = None
        ends = [self.flow_start == "EXTEND", self.flow_end == "EXTEND"]
        import itertools
        for flips in itertools.product((1.0, -1.0), repeat=3):      # the chosen sides first
            trial = [x * f for x, f in zip(sides, flips)]
            try:
                found = sc.surface_fillet_bridge(A, B, C, *trial, 1e-5 / _unit_m(), within=1e-5 / _unit_m(), extend=ends)     # Alias: 0.01 mm
            except ValueError:
                continue
            note = other_side(("surface 1", "surface 2", "surface 3"), sides, trial)
            sides = trial
            break
        if found is None:
            self.report({'WARNING'}, "Bridge Fillet: no ball touches all three surfaces")
            return {'CANCELLED'}
        spec = {"tool": "BRIDGEFILLET", "curves": [], "surfaces": [o.name for o in ss], "sides": sides,
                "tol": 1e-5 / _unit_m(), "within": 1e-5 / _unit_m(), "ends": ends,         # (without "ends": before 2026-12-27, from wall end to wall end)
                "range": [self.range_start, self.range_end] if self.modify_range else None,
                "explicit": [self.u_degree, self.v_degree, min(self.max_spans, 24)] if self.explicit else None}
        trim = trim_choice(self, False)
        res = self.run(context, lambda g: spec, "bridgefillet", [ss])
        if res == {'FINISHED'} and trim == "COS":
            contact_curves(context, [context.view_layer.objects.active])
        elif res == {'FINISHED'} and trim:
            from .surfedit import trim_with_uv
            _f, ua, uc, _r0, _r1 = found
            fil = context.view_layer.objects.active
            from .filletcut import goes_at, reopen_object, width
            reach = width(sc, A, ua, C, uc)
            for o, S, uv in ((ss[0], A, ua), (ss[2], C, uc)):
                reopen_object(sc, o, S, uv, reach)      # trimmed by an earlier fillet here: that cut opened first
            record_retrim(fil, [ss[0], ss[2]])
            centre = np.array(sc.surface_eval(surface_world(fil.name), [(0.5, 0.5)])[0][0])
            for o, uv in ((ss[0], ua), (ss[2], uc)):
                S = surface_world(o.name)
                trim_with_uv(o, uv, goes_at(sc, o, S, uv, centre), keep_click=False)
        if res == {'FINISHED'}:
            past = bridge_past(sc, surface_world(context.view_layer.objects.active.name), B, found[4])
            filletcheck.warn(self, [context.view_layer.objects.active], "; ".join(x for x in (note, f"{past} {ss[1].name}" if past else "") if x))
        return res


SYM_PLANES = [("XZ", "XZ (Y = 0)", "The usual car symmetry plane"), ("YZ", "YZ (X = 0)", ""), ("XY", "XY (Z = 0)", "")]
_SYM_AXIS = {"XZ": 1, "YZ": 0, "XY": 2}


def mirror_surface(S, plane):
    du, dv, ku, kv, nu, nv, pts, w = S
    ax = _SYM_AXIS[plane]
    q = [tuple(-c if i == ax else c for i, c in enumerate(p)) for p in pts]
    return (du, dv, ku, kv, nu, nv, q, w)


def symmetric_fillet(sc, S, plane, r, side_s, side_m, section, form, within=None):
    """Half of the fillet between S and its mirror image: the half on S's side of the symmetry plane
    (by symmetry the fillet's middle lies on the plane). Returns (half fillet SurfT, uv contact on S)."""
    M = mirror_surface(S, plane)
    f, ua, _ub = sc.surface_fillet(S, M, r, side_s, side_m, section, form, within=within)
    f = _transposed(f)                                      # U along, V across (as Alias)
    a, b = sc.surface_split(f, "v", 0.5)
    ax = _SYM_AXIS[plane]
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    sp = np.array(sc.surface_eval(S, [(0.5 * (ku[du] + ku[-du - 1]), 0.5 * (kv[dv] + kv[-dv - 1]))])[0][0])
    side = np.sign(sp[ax]) or 1.0

    def mid(h):
        return np.array(sc.surface_eval(h, [(0.5 * (h[2][h[0]] + h[2][-h[0] - 1]), 0.5 * (h[3][h[1]] + h[3][-h[1] - 1]))])[0][0])

    half = a if np.sign(mid(a)[ax]) == side else b
    return half, ua


class SURFCORE_OT_symmetric_fillet(_CurveTool, bpy.types.Operator):
    """Symmetric Fillet: a fillet between a surface and its mirror image across the symmetry plane; the half
    on the surface's side is kept, so it meets the plane at a right angle (Alias: degree 5 x 5, G1 Tangent)"""
    bl_idname = "surfcore.symmetric_fillet"
    bl_label = "Symmetric Fillet"
    plane: EnumProperty(name="Symmetry Plane", items=SYM_PLANES, default="XZ")
    section: EnumProperty(name="Section Type", items=[
        ("G1_TANGENT", "G1 Tangent", "Center Radius is the radius of curvature in the middle (Alias default)"),
        ("G1_CIRCULAR", "G1 Circular", "Circular section of constant radius")], default="G1_TANGENT")
    center_radius: FloatProperty(name="Center Radius", default=0.005, min=1e-6, unit='LENGTH')
    form: FloatProperty(name="Form Factor", default=0.5, min=0.1, max=2.0,
                        description="Shape of the section (Alias: 0.5; Alias takes 0.1 .. 2.0)")
    radius: FloatProperty(name="Radius", default=0.01, min=1e-6, unit='LENGTH')
    flip: bpy.props.BoolProperty(name="Flip", default=False)
    trim_type: EnumProperty(name="Trim Type", items=TRIM_TYPE_ITEMS, default="AUTOMATIC")
    trim: bpy.props.BoolProperty(name="Trim", default=True, options={'HIDDEN', 'SKIP_SAVE'})    # (older scripts: trim_choice)

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def draw(self, context):
        col = self.layout.column()
        col.prop(self, "plane")
        col.prop(self, "section")
        if self.section == "G1_TANGENT":
            col.prop(self, "center_radius")
            col.prop(self, "form")
        else:
            col.prop(self, "radius")
        col.prop(self, "flip")
        col.prop(self, "trim_type")

    def execute(self, context):
        from . import sc
        ss = _input_surfaces(context)
        if not ss:
            self.report({'INFO'}, "Pick the surface that runs into the symmetry plane")
            return {'CANCELLED'}
        r = self.center_radius if self.section == "G1_TANGENT" else self.radius
        made, trim = [], trim_choice(self)
        for o in ss:
            S = surface_world(o.name)
            Mr = mirror_surface(S, self.plane)
            sa0, sb0 = _side_toward_most(sc, S, Mr), _side_toward_most(sc, Mr, S)
            if self.flip:
                sa0, sb0 = -sa0, -sb0
            found, side = None, (sa0, sb0)
            for sd in ((sa0, sb0), (-sa0, sb0), (sa0, -sb0), (-sa0, -sb0)):
                try:
                    found = symmetric_fillet(sc, S, self.plane, r, sd[0], sd[1], self.section, self.form, filletcheck.position(context.scene))
                    side = sd
                    break
                except ValueError:
                    continue
            if found is None:
                self.report({'WARNING'}, f"{o.name}: no fillet of this radius fits against the mirror image")
                continue
            spec = {"tool": "SYMFILLET", "curves": [], "surfaces": [o.name], "radius": r, "plane": self.plane,
                    "section": self.section, "form": self.form, "side": side[0], "side_m": side[1], "within": filletcheck.position(context.scene)}
            res = self.run(context, lambda g: spec, "symfillet", [[o]])
            if res != {'FINISHED'}:
                continue
            fil = context.view_layer.objects.active
            made.append(fil)
            filletcheck.warn(self, [fil], other_side([o.name, "its mirror image"], (sa0, sb0), side))
            if trim == "COS":
                contact_curves(context, [fil])
            elif trim:
                from .surfedit import trim_with_uv
                from .filletcut import goes_at, reopen_object, width
                # trimmed by an earlier fillet here: that cut opened first (the width: from the contact to its mirror image)
                reopen_object(sc, o, S, found[1], width(sc, S, found[1], Mr, found[1]))
                record_retrim(fil, [o])
                centre = np.array(sc.surface_eval(surface_world(fil.name), [(0.5, 0.5)])[0][0])
                trim_with_uv(o, found[1], goes_at(sc, o, S, found[1], centre), keep_click=False)
        return {'FINISHED'} if made else {'CANCELLED'}


class SURFCORE_OT_round(_CurveTool, bpy.types.Operator):
    """Round: fillets along picked surface edges, each between the surface and its neighbour along the
    edge (Alias Round: radius 10 mm, circular, fillets trimmed). Click edges, Enter builds, Esc cancels"""
    bl_idname = "surfcore.round"
    bl_label = "Round"
    radius: FloatProperty(name="Radius", default=0.01, min=1e-6, unit='LENGTH')   # metres; Alias 10 mm
    section: EnumProperty(name="Section Type", items=[
        ("G1_CIRCULAR", "G1 Circular", "Circular section of constant radius"),
        ("G1_TANGENT", "G1 Tangent", "Surface Fillet's G1 Tangent section between the contacts of the ball of the Radius"),
        ("G2_CURVATURE", "G2 Curvature", "Curvature continuous with both surfaces: Surface Fillet's G2 section between the contacts of the ball "
                                         "of the Radius")],
        default="G1_CIRCULAR")
    ball_rule: bpy.props.StringProperty(default="ALIAS2027", options={'HIDDEN', 'SKIP_SAVE'})      # ("": rounds of v0.484.0 and older)
    META_KEEP = ("ball_rule",)
    form: FloatProperty(name="Form Factor", default=0.5, min=0.1, max=2.0,
                        description="Shape of the section (Alias: 0.5; Alias takes 0.1 .. 2.0)")
    trim: bpy.props.BoolProperty(name="Trim", default=True)
    trim_type: EnumProperty(name="Trim Type", items=[
        ("AUTOMATIC", "Automatic", "The surfaces trimmed to the fillets (Alias' default)"),
        ("COS", "Curves on Surface", "Curves on the surfaces along the contact lines, not trimmed"),
        ("OFF", "Off", "Neither")], default="AUTOMATIC")
    edges_json: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})

    def draw(self, context):
        col = self.layout.column()
        col.prop(self, "section")
        col.prop(self, "radius")
        if self.section != "G1_CIRCULAR":
            col.prop(self, "form")
        col.prop(self, "trim_type")

    def invoke(self, context, event):
        from .edges import picked
        from .prompts import set_status
        if picked(context.scene):
            return self.execute(context)
        set_status(context, self._prompt(context))
        from .prompts import running
        running(self, lambda c: None)            # another tool chosen: ends (new_tool clears the status bar)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _prompt(self, context):
        from .edges import picked
        return (f"Round: fillets along surface edges.   Click the edges ({len(picked(context.scene))} picked; "
                f"click again to unpick)   Enter/Space: build   Esc: cancel")

    def modal(self, context, event):
        from .edges import edge_at, picked, set_picked
        from .prompts import _viewport_at, set_status, stopped
        if stopped(self):                        # another tool was chosen
            return {'CANCELLED'}
        if event.type == 'ESC' and event.value == 'PRESS':
            set_status(context, None)
            return {'CANCELLED'}
        if event.type in {'RET', 'NUMPAD_ENTER', 'SPACE'} and event.value == 'PRESS':
            if not picked(context.scene):                # (it goes on waiting, as the tools of prompts.prepare)
                self.report({'INFO'}, "Round: no edges picked. Click the edges to round")
                return {'RUNNING_MODAL'}
            set_status(context, None)
            return self.execute(context)
        if event.type == 'LEFTMOUSE' and event.value == 'CLICK' and _viewport_at(context, event) is not None:
            return {'RUNNING_MODAL'}                     # the edge was picked on PRESS: the pick tool must not pick the surface as well
        if event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            hit = _viewport_at(context, event)   # not the sidebar lying over the view: the palette stays usable
            if hit is not None:
                win, area, region = hit
                with context.temp_override(window=win, area=area, region=region):
                    e = edge_at(bpy.context, (event.mouse_x - region.x, event.mouse_y - region.y))
                if e is not None:
                    cur = picked(context.scene)
                    cur = [x for x in cur if x != e] if e in cur else cur + [e]
                    set_picked(context.scene, cur)
                set_status(context, self._prompt(context))
                return {'RUNNING_MODAL'}
        return {'PASS_THROUGH'}

    def execute(self, context):
        from .edges import ROUND_TOL_M, neighbour, picked, set_picked
        from .trimedge import label
        from .units import to_units
        if self.edges_json:
            edges = [tuple(e) for e in json.loads(self.edges_json)]
        else:
            edges = picked(context.scene)
            self.edges_json = json.dumps([list(e) for e in edges])
        tol = to_units(ROUND_TOL_M, context.scene)
        made, missing, fillets, notes = 0, [], [], []
        for name, e in edges:
            nb = neighbour(context, name, e, tol)
            if nb is None or name not in bpy.data.objects:
                missing.append(f"{name} {label(e)}")
                continue
            ss = [bpy.data.objects[name], bpy.data.objects[nb]]
            from . import sc as _sc
            from .trimedge import curve
            deg = curve(name, e)[0]
            extra = {"along_degree": deg, "tol": context.scene.surfcore_tol_position, **({"ball": True} if self.ball_rule else {})}
            trim = "OFF" if not self.trim else self.trim_type
            trim = {"AUTOMATIC": True, "OFF": False}.get(trim, trim)
            self.side_note = ""
            if make_fillet(self, context, ss, self.section, self.radius, self.form, False, False, trim, extra) == {'FINISHED'}:
                notes += [self.side_note] * bool(self.side_note)
                made += 1
                fillets.append(context.view_layer.objects.active)
        set_picked(context.scene, [])
        self.report({'INFO'} if made else {'WARNING'}, f"Round: {made} fillet(s)"
                    + (f"; no neighbouring surface along {', '.join(missing)}" if missing else ""))
        filletcheck.warn(self, fillets, "; ".join(notes))
        return {'FINISHED'} if made else {'CANCELLED'}


def offset_deviation(context, ob, per_span=6):
    """Show Deviation of Surface Offset: the offset surface `ob` (history tool OFFSET) against the exact offset of
    its original (point + distance x unit normal) on a grid over the original; a deviation locator at the largest
    distance. Returns the largest distance as text, or None."""
    from . import sc
    from .diagnose import deviation_locator
    from .surfedit import _mm
    try:
        spec = json.loads(ob.get(BUILD_KEY, "{}"))
    except (TypeError, ValueError):
        return None
    if spec.get("tool") != "OFFSET" or not spec.get("surfaces"):
        return None
    A = surface_world(spec["surfaces"][0])
    B = surface_world(ob.name)
    d = float(spec.get("distance", 0.0))
    du, dv, ku, kv = A[0], A[1], A[2], A[3]
    nu = per_span * max(len(set(ku[du:len(ku) - du])) - 1, 1) + 1
    nv = per_span * max(len(set(kv[dv:len(kv) - dv])) - 1, 1) + 1
    uv = [(float(u), float(v)) for u in np.linspace(ku[du], ku[-du - 1], nu)
          for v in np.linspace(kv[dv], kv[-dv - 1], nv)]
    ev = sc.surface_eval(A, uv)
    P = np.array(ev[0], dtype=np.float64)
    N = np.array(ev[1], dtype=np.float64)
    N /= np.maximum(np.linalg.norm(N, axis=1), 1e-300)[:, None]
    X = P + d * N
    Q, dist = [], []
    for x in X:
        u, v, dd = sc.surface_closest(B, tuple(map(float, x)))
        Q.append(sc.surface_eval(B, [(u, v)])[0][0])
        dist.append(float(dd))
    Q = np.array(Q, dtype=np.float64)
    ext = float(np.linalg.norm(X.max(0) - X.min(0)))
    deviation_locator(context, ob.name + "_deviation", X, Q, np.array(dist), {"max": True, "min": False,
                                                                           "comb": True}, ext)
    return f"{ob.name} {_mm(max(dist))}"


class SURFCORE_OT_surface_offset(_CurveTool, bpy.types.Operator):
    """Surface Offset (Alias Object Edit > Offset): a new surface at a distance along the normals, with the
    original's degrees and knots, more spans only where the deviation tolerance needs them (with history)"""
    bl_idname = "surfcore.surface_offset"
    bl_label = "Offset Surface"
    distance: FloatProperty(name="Offset Distance", default=0.005, unit='LENGTH',
                            description="As Alias' curve offset window: 5 mm")
    flip: bpy.props.BoolProperty(name="Flip Offset", default=False)
    tolerance: FloatProperty(name="Deviation Tolerance", default=0.0001, min=1e-9, unit='LENGTH', precision=5,
                             description="As Alias' curve offset window: 0.1 mm")
    show_deviation: bpy.props.BoolProperty(
        name="Show Deviation", default=False,
        description="After building, a deviation locator with the largest distance of each offset from the exact "
                    "offset of the original (Alias' pref mo_surface_offset_show_deviation: off)")
    create_trim: bpy.props.BoolProperty(name="Create Trim", default=True,
                                        description="A trimmed surface's offset is trimmed the same way (Alias default)")
    both: bpy.props.BoolProperty(name="Both Sides", default=False, description="An offset on each side (Alias: off)")
    keep_continuity: bpy.props.BoolProperty(name="Keep Continuity", default=False,
                                            description="Picked surfaces tangent to each other: their offsets are "
                                                        "made tangent along the shared edges (Alias: off)")
    continuity: bpy.props.EnumProperty(name="Continuity", default='G1', items=[
        ('G1', "G1", "Tangent (Alias default)"),
        ('G2', "G2", "Alias 2027.1 gave the G1 result on its one-span test; built as G1")])
    create_wall: bpy.props.BoolProperty(name="Create Wall", default=False,
                                        description="Ruled surfaces from the original's edges to the offset's edges "
                                                    "(untrimmed surfaces; Alias: off)")
    edge_accuracy: bpy.props.BoolProperty(name="Edge Accuracy", default=False,
                                          description="Also check the deviation on the surface's edges (Alias: off)")
    mode: bpy.props.EnumProperty(name="Offset Mode", default='AUTOMATIC', items=[
        ('AUTOMATIC', "Automatic", "The original's knots, spans added where the tolerance needs them (Alias default)"),
        ('CV', "CV Offset", "The original's degrees and knots, every CV moved once (as Alias)"),
        ('EXPLICIT', "Explicit", "Degrees and spans as given, the breaks evenly spaced"),
        ('ORIGINAL', "Original", "The original's degrees and knots, no spans added")])
    degree_type: bpy.props.EnumProperty(name="Degree Type", default='EXPLICIT', items=[
        ('EXPLICIT', "Explicit", "U and V degree as given (Alias default)"),
        ('MIN', "Min UV", "The original's degrees, raised to Degree where lower")])
    min_degree: bpy.props.IntProperty(name="Degree", default=2, min=1, max=9, description="Min UV (Alias default 2)")
    u_degree: bpy.props.IntProperty(name="U Degree", default=3, min=1, max=9)
    v_degree: bpy.props.IntProperty(name="V Degree", default=3, min=1, max=9)
    u_spans: bpy.props.IntProperty(name="U Spans", default=1, min=1, max=64)
    v_spans: bpy.props.IntProperty(name="V Spans", default=1, min=1, max=64)
    spans_type: bpy.props.EnumProperty(name="Spans Type", default='EXPLICIT', items=[
        ('EXPLICIT', "Explicit", "U and V spans as given, the breaks evenly spaced (Alias default)"),
        ('MAX', "Max UV", "Spans added where the tolerance needs them (as Automatic), at most Spans in each "
                          "direction")])
    max_spans: bpy.props.IntProperty(name="Spans", default=1, min=1, max=64, description="Max UV (Alias default 1)")

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "mode")
        lay.prop(self, "distance")
        lay.prop(self, "flip")
        if self.mode == 'EXPLICIT':
            lay.row().prop(self, "degree_type", expand=True)
            col = lay.column(align=True)
            for n in ("u_degree", "v_degree") if self.degree_type == 'EXPLICIT' else ("min_degree",):
                col.prop(self, n)
            lay.row().prop(self, "spans_type", expand=True)
            col = lay.column(align=True)
            for n in ("u_spans", "v_spans") if self.spans_type == 'EXPLICIT' else ("max_spans",):
                col.prop(self, n)
            if self.spans_type == 'MAX':
                lay.prop(self, "tolerance")
        else:
            if self.mode == 'AUTOMATIC':
                lay.prop(self, "tolerance")
                lay.prop(self, "edge_accuracy")
        lay.prop(self, "create_trim")
        lay.prop(self, "both")
        lay.prop(self, "create_wall")
        lay.prop(self, "keep_continuity")
        row = lay.row()
        row.active = self.keep_continuity
        row.prop(self, "continuity", expand=True)
        lay.prop(self, "show_deviation")

    def execute(self, context):
        from .importing import TRIM_KEY
        ss = _input_surfaces(context)
        if not ss:
            self.report({'INFO'}, "Pick one or more surfaces")
            return {'CANCELLED'}
        ss = without_creases(self, ss)
        if not ss:
            return {'CANCELLED'}
        d = -self.distance if self.flip else self.distance
        signs = (1.0, -1.0) if self.both else (1.0,)
        groups = [[s, sg] for s in ss for sg in signs]
        if self.create_wall:                    # Alias: wall, wall#2 .. (untrimmed surfaces only here)
            groups += [[s, sg, e] for s in ss if not s.get(TRIM_KEY) for sg in signs for e in WALL_EDGES]

        keep = {}
        if self.keep_continuity and len(ss) > 1:      # Alias: offsets of tangent neighbours made tangent
            from .units import mm_per_unit
            tol = 1e-3 / mm_per_unit(context.scene)   # edges meeting within 0.001 mm
            W = {s.name: surface_world(s.name) for s in ss}
            for a in ss:
                keep[a.name] = [[b.name, ea, eb, rev] for b in ss if b is not a
                                for ea, eb, rev in shared_edges(W[a.name], W[b.name], tol)]

        def spec(g):
            sp = {"tool": "OFFSET" if len(g) == 2 else "OFFSETWALL", "rule": "ALIAS2027B", "curves": [], "surfaces": [g[0].name],
                  "distance": d * g[1], "tolerance": self.tolerance, "create_trim": self.create_trim,
                  "edge_accuracy": self.edge_accuracy, "mode": self.mode,
                  "explicit": ([self.u_degree, self.v_degree] if self.degree_type == 'EXPLICIT'
                               else [-self.min_degree, -self.min_degree])
                              + ([self.u_spans, self.v_spans] if self.spans_type == 'EXPLICIT'
                                 else [-self.max_spans, -self.max_spans])}
            if len(g) == 3:
                sp["edge"] = g[2]
            elif keep.get(g[0].name):
                sp["keep"] = keep[g[0].name]
                sp["continuity"] = self.continuity
                sp["surfaces"] += sorted({k[0] for k in keep[g[0].name]})
            return sp

        before = set(bpy.data.objects.keys())
        r = self.run(context, spec, lambda g: "offset" if len(g) == 2 else "wall", groups)
        if 'FINISHED' in r and self.show_deviation:     # Alias: the offsets' deviation from the exact offset
            worst = []
            for ob in [o for o in bpy.data.objects if o.name not in before and BUILD_KEY in o]:
                res = offset_deviation(context, ob)
                if res is not None:
                    worst.append(res)
            if worst:
                self.report({'INFO'}, "Show Deviation: largest " + ", ".join(worst))
        return r


class SURFCORE_OT_variable_offset(_CurveTool, bpy.types.Operator):
    """Variable Surface Offset (Alias): an offset surface with its own distance at each corner (bilinear between
    them), the original's degrees and knots, more spans only where the tolerance needs them (with history)"""
    bl_idname = "surfcore.variable_offset"
    bl_label = "Variable Surface Offset"
    # Alias' Corner 1..4 (5 mm each): U0 V0, U1 V0, U1 V1, U0 V1 (alias_check/OFFSET_2027.md)
    d00: FloatProperty(name="Corner 1", default=0.005, unit='LENGTH', description="Offset at the corner U0 V0")
    d10: FloatProperty(name="Corner 2", default=0.005, unit='LENGTH', description="Offset at the corner U1 V0")
    d11: FloatProperty(name="Corner 3", default=0.005, unit='LENGTH', description="Offset at the corner U1 V1")
    d01: FloatProperty(name="Corner 4", default=0.005, unit='LENGTH', description="Offset at the corner U0 V1")
    tolerance: FloatProperty(name="Deviation Tolerance", default=0.0001, min=1e-9, unit='LENGTH', precision=5)

    def execute(self, context):
        ss = _input_surfaces(context)
        if not ss:
            self.report({'INFO'}, "Pick one or more surfaces")
            return {'CANCELLED'}
        ss = without_creases(self, ss)
        if not ss:
            return {'CANCELLED'}
        corners = [self.d00, self.d10, self.d01, self.d11]
        res = self.run(context, lambda g: {"tool": "VAROFFSET", "rule": "ALIAS2027B", "curves": [], "surfaces": [g[0].name],
                                           "corners": corners, "tolerance": self.tolerance}, "varoffset",
                       [[s] for s in ss])
        made = context.view_layer.objects.active
        if res == {'FINISHED'} and made is not None and (self.options.is_invoke or self.options.is_repeat):
            from .varoffman import start_later           # Alias: the corner manipulators
            start_later(made.name)
        return res


class SURFCORE_OT_set_planar(_CurveTool, bpy.types.Operator):
    """Set Planar: a trimmed plane bounded by closed planar curves or surface edges (outer boundary and holes)"""
    bl_idname = "surfcore.set_planar"
    bl_label = "Set Planar"

    chain_select: bpy.props.BoolProperty(name="Chain Select", default=True,     # (Alias' mo_planar_srf_chain_select: on)
                                         description="A picked boundary curve brings every visible curve tangent-continuous with it "
                                                     "as part of the boundary (Alias: on)")

    def execute(self, context):
        from .edges import set_picked
        from .trimedge import picked_with, runs
        cs = _input_curves(context)
        edges = picked_with(context, cs)[0]
        if not cs and not edges:
            self.report({'INFO'}, "Pick closed planar curves or surface edges (Pick > Edge)")
            return {'CANCELLED'}
        from .chainrun import chain_on
        on = chain_on(self)
        if edges:                               # surface edges, also trim edges, with the curves
            if on:
                from .curveedit import chained
                cs = chained(context, cs)
                edges = [e for r in runs(context, edges, True) for e in r]
            # (as Alias 2027.1 the curves come first, whatever the picking order: a plane they share is that of the edge picked last)
            inputs = [["C", o.name] for o in cs] + [["E", n, e] for n, e in edges]
            from . import sc
            try:
                sets = [[inputs[i] for i in s] for s in planar_sets(sc, [rail_input_curve(it) for it in inputs], _planar_open_mm(inputs))]
            except ValueError as e:
                self.report({'WARNING'}, f"Set Planar: {e}")
                return {'CANCELLED'}
            todo = iter([{"tool": "PLANAR", "rule": "ALIAS2027C", "curves": [it[1] for it in s if it[0] == "C"],
                          "surfaces": list(dict.fromkeys(it[1] for it in s if it[0] == "E")), "inputs": s} for s in sets])
            r = self.run(context, lambda _g: next(todo), "planar", [[bpy.data.objects[s[0][1]]] for s in sets])
            if r == {'FINISHED'}:
                set_picked(context.scene, [])
            return r
        if on:                                  # the tangent runs through the picked curves (curveedit.chain_runs); not compared with Alias
            from .curveedit import chained
            cs = chained(context, cs)
        from . import sc
        try:
            sets = [[cs[i] for i in s] for s in planar_sets(sc, [curve_world(o) for o in cs])]
        except ValueError as e:
            self.report({'WARNING'}, f"Set Planar: {e}")
            return {'CANCELLED'}
        return self.run(context, lambda g: {"tool": "PLANAR", "rule": "ALIAS2027C", "curves": [o.name for o in g]}, "planar", sets)


def _bernstein(n, t):
    from math import comb
    t = np.asarray(t, dtype=np.float64)[:, None]
    i = np.arange(n + 1)[None, :]
    return np.array([[comb(n, k) for k in range(n + 1)]], dtype=np.float64) * t ** i * (1.0 - t) ** (n - i)


def _cube_edge(A, B, D=4, m=81):
    """A cube edge pushed onto the unit sphere (the great arc between the normalized corners, equal angles), as a
    degree-D Bezier fitted by least squares with the corners kept. Computed in one direction for both faces, so
    neighbouring patches share their edge CVs exactly."""
    key = (tuple(A), tuple(B))
    if key[0] > key[1]:
        return _cube_edge(B, A, D, m)[::-1]
    a0, b0 = np.asarray(A, dtype=np.float64), np.asarray(B, dtype=np.float64)
    a0, b0 = a0 / np.linalg.norm(a0), b0 / np.linalg.norm(b0)
    om = math.acos(float(np.clip(a0 @ b0, -1.0, 1.0)))
    t = np.linspace(0.0, 1.0, m)
    P = (np.sin((1 - t) * om)[:, None] * a0 + np.sin(t * om)[:, None] * b0) / math.sin(om)
    M = _bernstein(D, t)
    X = np.linalg.lstsq(M[:, 1:D], P - np.outer(M[:, 0], a0) - np.outer(M[:, D], b0), rcond=None)[0]
    return np.vstack([a0, X, b0])


def inflated_cube(r, c, D=4, m=41):
    """Alias' Sphere Type Self Inflated Cube (2024 help: "six quartic single span NURBS surfaces stitched into a
    shell"): each face of a cube pushed onto the sphere (equal angles across the face), a degree-4 Bezier patch
    fitted by least squares with its edges (shared with the neighbours) fixed; normals outward. Within 0.19 % of
    the radius (Alias' own fit is not known). Returns six SurfT."""
    t = np.linspace(0.0, 1.0, m)
    a = np.tan(math.pi / 4.0 * (2.0 * t - 1.0))
    Mu = _bernstein(D, t)
    K = np.einsum('ai,bj->abij', Mu, Mu).reshape(m * m, -1)
    out = []
    for ax in range(3):
        for sgn in (-1.0, 1.0):
            def fmap(x, y):
                v = np.zeros(np.shape(x) + (3,))
                v[..., ax], v[..., (ax + 1) % 3], v[..., (ax + 2) % 3] = sgn, x, y
                return v
            corner = lambda i, j: tuple(map(float, fmap(-1.0 + 2 * i, -1.0 + 2 * j)))
            G = np.zeros((D + 1, D + 1, 3))
            fixed = np.zeros((D + 1, D + 1), dtype=bool)
            for (i0, j0, i1, j1, sl) in ((0, 0, 0, 1, (0, slice(None))), (1, 0, 1, 1, (D, slice(None))),
                                         (0, 0, 1, 0, (slice(None), 0)), (0, 1, 1, 1, (slice(None), D))):
                G[sl] = _cube_edge(corner(i0, j0), corner(i1, j1), D)
                fixed[sl] = True
            Aa, Bb = np.meshgrid(a, a, indexing='ij')
            F = fmap(Aa, Bb).reshape(-1, 3)
            F /= np.linalg.norm(F, axis=1, keepdims=True)
            fx, Gf = fixed.reshape(-1), G.reshape(-1, 3)
            Gf[~fx] = np.linalg.lstsq(K[:, ~fx], F - K[:, fx] @ Gf[fx], rcond=None)[0]
            G = Gf.reshape(D + 1, D + 1, 3)
            if sgn < 0:                         # u x v along +axis: transposed on the negative faces (outward)
                G = G.transpose(1, 0, 2)
            kn = [0.0] * (D + 1) + [1.0] * (D + 1)
            out.append((D, D, kn, list(kn), D + 1, D + 1,
                        [tuple(map(float, np.asarray(c) + r * q)) for q in G.reshape(-1, 3)], None))
    return out


def _flat_patch(sc, P00, P01, P10, P11, deg):
    """A bilinear patch at degree 1 or raised to degree deg (one span, the CVs evenly spaced: the same plane)."""
    n = deg + 1
    P00, P01, P10, P11 = (np.asarray(x, dtype=np.float64) for x in (P00, P01, P10, P11))
    pts = [tuple(map(float, (1 - i / deg) * ((1 - j / deg) * P00 + j / deg * P01)
                     + i / deg * ((1 - j / deg) * P10 + j / deg * P11))) for i in range(n) for j in range(n)]
    return sc.bezier_surface(n, n, pts)


class SURFCORE_OT_primitive(bpy.types.Operator):
    """NURBS primitives: sphere, cylinder, cone, torus, plane, cube (at the 3D cursor)"""
    bl_idname = "surfcore.primitive"
    bl_label = "NURBS Primitive"
    bl_options = {'REGISTER', 'UNDO'}
    kind: EnumProperty(name="Primitive", items=[("SPHERE", "Sphere", ""), ("CYLINDER", "Cylinder", ""),
                                                 ("CONE", "Cone", ""), ("TORUS", "Torus", ""), ("PLANE", "Plane", ""),
                                                 ("CUBE", "Cube", "")], default="SPHERE")
    size: FloatProperty(name="Radius / size", default=1.0, min=1e-6, unit='LENGTH')
    height: FloatProperty(name="Height", default=2.0, min=1e-6, unit='LENGTH')
    minor: FloatProperty(name="Minor radius", default=0.25, min=1e-6, unit='LENGTH')
    relative: bpy.props.BoolProperty(name="Relative Size", default=False,
                                     description="Torus: the minor radius is Axis Ratio x the major radius (Alias: "
                                                 "off, absolute radii)")
    axis_ratio: FloatProperty(name="Axis Ratio", default=0.2, min=1e-3, max=10.0,
                              description="Torus with Relative Size: minor / major radius (Alias default 0.2)")
    degree: IntProperty(name="Degree", default=3, min=1, max=7,
                        description="Sphere, Cylinder, Cone, Torus: degree both ways (Alias default 3)")
    sections: IntProperty(name="Sections", default=8, min=1, max=64,
                          description="Spans around the axis (Alias default 8; the sphere has half as many along)")
    sweep: FloatProperty(name="Sweep", default=360.0, min=1.0, max=360.0,
                         description="Degrees around the axis (Alias default 360: periodic; 180: half)")
    caps: IntProperty(name="Caps", default=2, min=0, max=2,
                      description="Cylinder: 0 none, 1 bottom, 2 both (Alias default 2); Cone: 0 or 1 (base)")
    sphere_type: EnumProperty(name="Sphere Type", default="SURFACE", items=[
        ("SURFACE", "Surface", "One surface around the axis (Degree, Sections, Sweep)"),
        ("CUBE", "Self Inflated Cube", "Six quartic single-span surfaces, a cube pushed onto the sphere, stitched "
                                       "into a shell (Alias 2024)")])
    object_degree: EnumProperty(name="Object Degree", default="1", items=[
        ("1", "1 (Linear)", "Plane / Cube: bilinear faces"),
        ("3", "3 (Cubic)", "Plane / Cube: bicubic faces, one span (the same flat faces)")])

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "kind")
        if self.kind == "SPHERE":
            lay.prop(self, "sphere_type")
        lay.prop(self, "size")
        if self.kind in ("CYLINDER", "CONE"):
            lay.prop(self, "height")
        if self.kind == "TORUS":
            lay.prop(self, "relative")
            lay.prop(self, "axis_ratio" if self.relative else "minor")
        if self.kind in ("SPHERE", "CYLINDER", "CONE", "TORUS") and not (self.kind == "SPHERE"
                                                                         and self.sphere_type == "CUBE"):
            for p in ("degree", "sections", "sweep"):
                lay.prop(self, p)
        if self.kind in ("PLANE", "CUBE"):
            lay.prop(self, "object_degree")
        if self.kind in ("CYLINDER", "CONE"):
            lay.prop(self, "caps")

    def execute(self, context):
        from . import create_cage, rebuild_display, sc
        c = np.array(context.scene.cursor.location, dtype=np.float64)
        P = lambda *x: tuple(map(float, c + np.array(x)))
        r, h = self.size, self.height
        z = (0.0, 0.0, 1.0)
        surfs = []
        deg, sec = self.degree, self.sections   # Alias: degree 3, 8 sections, 360 degrees, smooth all round
        caps = []
        try:
            ring = _arc_ring(sc, deg, sec, self.sweep)
        except ValueError as e:
            self.report({'WARNING'}, f"Primitive: {e}")
            return {'CANCELLED'}
        shell = False
        if self.kind == "SPHERE" and self.sphere_type == "CUBE":
            surfs, shell = inflated_cube(r, c), True
        elif self.kind == "SPHERE":
            half = [(r * math.sin(a), 0.0, -r * math.cos(a)) for a in np.linspace(0.0, math.pi, 81)]
            prof = sc.curve_fit(half, deg, max(sec // 2, 1))
            surfs = [_around_z(prof, ring, c, flip=True, deg=deg)]
        elif self.kind == "CYLINDER":
            surfs = [_around_z((1, [0.0, 0.0, 1.0, 1.0], [(r, 0, 0), (r, 0, h)], None), ring, c, flip=True, deg=deg)]
            caps = [(0.0, False), (h, True)][:self.caps]   # Alias: caps on both ends (2), the bottom (1)
        elif self.kind == "CONE":
            surfs = [_around_z((1, [0.0, 0.0, 1.0, 1.0], [(r, 0, 0), (0, 0, h)], None), ring, c, flip=True, deg=deg)]
            caps = [(0.0, False)][:self.caps]               # Alias: base cap
        elif self.kind == "TORUS":
            rd, rk, rp = _unit_ring(sc, deg, sec)           # the section stays a full circle
            mr = self.axis_ratio * r if self.relative else self.minor
            prof = (rd, rk, [(r + mr * x, 0.0, mr * y) for x, y in rp], None)
            surfs = [_around_z(prof, ring, c, deg=deg)]
        elif self.kind == "PLANE":
            surfs = [_flat_patch(sc, P(-r, -r, 0), P(-r, r, 0), P(r, -r, 0), P(r, r, 0), int(self.object_degree))]
        else:
            q = [(-r, -r), (-r, r), (r, -r), (r, r)]
            for ax in range(3):
                for s in (-r, r):
                    pts = []
                    for a, b in q:
                        v = [0.0, 0.0, 0.0]
                        v[ax], v[(ax + 1) % 3], v[(ax + 2) % 3] = s, a, b
                        pts.append(P(*v))
                    surfs.append(_flat_patch(sc, *pts, int(self.object_degree)))
        for zc, top in caps:                # Alias: untrimmed disks, degree 3, 1 span radial x 8 around
            disk = _around_z((1, [0.0, 0.0, 1.0, 1.0], [(r, 0, zc), (0, 0, zc)], None), ring, c,
                             flip=not top, u_around=False, deg=deg)
            surfs.append(disk)
        made = []
        coll = context.collection
        if shell:                                   # stitched into a shell (as Shell Stitch makes one)
            coll = bpy.data.collections.new("shell")
            context.scene.collection.children.link(coll)
        for s in surfs:
            ob = create_cage(self.kind.lower(), s, [coll])
            if shell:
                ob["sc_shell"] = coll.name
            rebuild_display(ob)
            made.append(ob)
        for o in context.selected_objects:
            o.select_set(False)
        for o in made:
            o.select_set(True)
        context.view_layer.objects.active = made[-1]
        from . import sync_display_selection
        sync_display_selection(context.view_layer)
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_extrude, SURFCORE_OT_revolve, SURFCORE_OT_skin, SURFCORE_OT_square, SURFCORE_OT_multi_blend,
           SURFCORE_OT_bridge_fillet, SURFCORE_OT_rail,
           SURFCORE_OT_profile, SURFCORE_OT_round,
           SURFCORE_OT_tube_flange, SURFCORE_OT_draft, SURFCORE_OT_flange, SURFCORE_OT_surface_fillet,
           SURFCORE_OT_surface_offset, SURFCORE_OT_set_planar, SURFCORE_OT_primitive, SURFCORE_OT_symmetric_fillet, SURFCORE_OT_variable_offset)


def draw_buttons(layout):
    col = layout.column(align=True)
    row = col.row(align=True)
    row.operator("surfcore.extrude", icon='MOD_SOLIDIFY')
    row.operator("surfcore.revolve", icon='MOD_SCREW')
    row = col.row(align=True)
    row.operator("surfcore.skin", icon='MOD_SIMPLEDEFORM')
    row.operator("surfcore.square", icon='MESH_PLANE')
    row = col.row(align=True)
    row.operator("surfcore.rail", text="Rail")
    row.operator("surfcore.set_planar", text="Set Planar")
    row = col.row(align=True)
    row.operator("surfcore.draft", text="Draft")
    row.operator("surfcore.flange", text="Flange")
    row.operator("surfcore.tube", text="Tube")
    row = col.row(align=True)
    row.operator("surfcore.surface_fillet", text="Fillet")
    row.operator("surfcore.surface_offset", text="Offset")
    col.operator_menu_enum("surfcore.primitive", "kind", text="Primitives")


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    filletcheck.stop()
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
