# SPDX-License-Identifier: GPL-3.0-or-later
"""Curve edit tools (Alias Curve Edit palette): rebuild, reverse, extend, offset, planarize,
smooth, break, join, duplicate, fit, fillet, project tangent, trim, insert edit point.

They work on the picked Surfcore curves; the options can be changed afterwards in the
redo panel (Alias' option boxes). Tools that change a curve keep its history links:
surfaces built from it update.
"""
import json
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty

from . import curvefit, dense
from .nametable import object_named


def _sc():
    from . import sc
    return sc


def picked_curves(context):
    from .curves import is_sc_curve
    from .surftools import _pick_order
    sel = [o for o in context.selected_objects if is_sc_curve(o) and not o.get("sc_display")]
    order = {n: i for i, n in enumerate(_pick_order)}
    return sorted(sel, key=lambda o: order.get(o.name, -1))


def world(ob):
    from .curves import curve_tuple
    return curve_tuple(ob, world=True)


def replace_curve(ob, crv_world, tell=True):
    """Write a world-space curve tuple into an existing curve object (keeps its transform). tell: as in surfedit.replace_surface."""
    from . import to_local
    from .curves import rebuild_display, write_curve
    deg, knots, pts, w = crv_world
    write_curve(ob, (deg, list(knots), to_local(ob, pts), w))
    rebuild_display(ob)
    if not tell:
        return
    try:
        from .surftools import update_builds_using
        update_builds_using(ob.name)
        from .autoalign import curve_changed
        curve_changed(ob)
    except Exception as e:            # history must never break an edit
        print("Surfcore history:", e)


def new_curve(context, name, crv_world, like=None):
    from . import to_local
    from .curves import new_curve_object, rebuild_display, write_curve
    deg, knots, pts, w = crv_world
    ob = new_curve_object(context, name, "EDIT", pts[0])
    if like is not None:
        for c in list(ob.users_collection):
            c.objects.unlink(ob)
        for c in like.users_collection:
            c.objects.link(ob)
    write_curve(ob, (deg, list(knots), to_local(ob, pts), w), controls=False)
    rebuild_display(ob)
    return ob


def _select(context, obs):
    from . import remember_selection
    for o in context.selected_objects:
        o.select_set(False)
    remember_selection(context.view_layer)              # (else a curve changed in place counts as unpicked with its display: it was left unpicked)
    for o in obs:
        o.select_set(True)
    if obs:
        context.view_layer.objects.active = obs[-1]
    from . import sync_display_selection
    sync_display_selection(context.view_layer)


def view_axis(op, context):
    """The view direction at the tool's first run, kept in op.sc_view so that re-running the
    tool from the options window (where there is no 3D view) gives the same result."""
    v = tuple(op.sc_view) if hasattr(op, "sc_view") else (0.0, 0.0, 0.0)
    if any(v):
        return v
    rv3d = getattr(context, "region_data", None)
    v = tuple(map(float, rv3d.view_rotation.to_matrix().col[2])) if rv3d is not None else (0.0, 0.0, 1.0)
    if hasattr(op, "sc_view"):
        op.sc_view = v
    return v


VIEW_PROP = bpy.props.FloatVectorProperty(size=3, default=(0.0, 0.0, 0.0), options={'HIDDEN', 'SKIP_SAVE'})


def _plane_normal(crv, context, op=None):
    """Normal of the curve's plane; for a straight curve the view direction. A curve that is not planar: the best plane of its
    points at the Greville abscissae (Alias 2027.1's Auto plane, 0.0002 degrees on the one twisted curve measured,
    alias_check/OFFSET_2027.md). A best-fit normal has no sign of its own:
    the one with the largest component positive is taken, so that curves near the XY plane have +Z whatever their
    direction or the object's matrix (as Alias' offsets lie, alias_check/OFFSET_2027.md)."""
    pts = np.array(crv[2], dtype=np.float64)
    if crv[0] > 1 and len(crv[1]) == len(pts) + crv[0] + 1 and len(pts) >= 3:
        g = [sum(crv[1][i + 1:i + crv[0] + 1]) / crv[0] for i in range(len(pts))]
        pts = np.array([_sc().curve_eval(crv, float(u), 0)[0] for u in g], dtype=np.float64)
    if len(pts) >= 3:
        c = pts - pts.mean(axis=0)
        _u, s, vt = np.linalg.svd(c)
        if len(s) >= 2 and s[1] > 1e-9 * max(s[0], 1e-300):
            n = vt[2]
            m = np.abs(n).max()
            k = max(i for i in range(3) if abs(n[i]) > (1.0 - 1e-6) * m)     # (equal ones: the last axis)
            return tuple(map(float, n if n[k] > 0 else -n))
    if op is not None:
        return view_axis(op, context)
    rv3d = getattr(context, "region_data", None)
    if rv3d is not None:
        return tuple(map(float, rv3d.view_rotation.to_matrix().col[2]))
    return (0.0, 0.0, 1.0)


def _length(crv):
    p = np.array(_sc().curve_polyline(crv, 16))
    return float(np.linalg.norm(np.diff(p, axis=0), axis=1).sum())


def _norm_param(crv, u):
    k = crv[1]
    a, b = k[crv[0]], k[len(k) - crv[0] - 1]
    return (u - a) / (b - a) if b > a else 0.0


class _Edit:
    bl_options = {'REGISTER', 'UNDO'}
    need = 1

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def curves(self, context):
        cs = picked_curves(context)
        if len(cs) < self.need:
            self.report({'INFO'}, f"{self.bl_label}: pick {self.need} curve(s) first")
            return None
        return cs


def chain_select_prop():
    """Alias' Chain Select of the curve tools (mo_rebuild_crv_chain_select, mo_extend_chain, mo_attach_chain_select,
    mo_curve_offset_chain_selection: off)."""
    return BoolProperty(name="Chain Select", default=False,
                        description="The picked curve and every curve tangent-continuous with it are taken (Alias: off)")


def chain_runs(context, cs):
    """Chain Select: the runs of the picked curves [([(object, reversed)], closed)], every visible curve tangent-continuous
    with a picked one added (trimtool.chain_of, 1 degree), in run order and running the picked curve's way
    (chainrun.link); every curve once. A picked curve that meets none is a run of its own."""
    from .chainrun import link
    from .trimtool import chain_of
    out, used = [], set()
    for o in cs:
        if o.name in used:
            continue
        group = [o] + [x for x in chain_of(context, o) if x.name not in used]
        members, closed = link(_sc(), [world(x) for x in group])[0]      # (the first run holds the picked curve)
        run = [(group[i], r) for i, r in members]
        used.update(x.name for x, _r in run)
        out.append((run, closed))
    return out


def chained(context, cs):
    """The picked curves with what Chain Select adds, each once."""
    return [x for run, _closed in chain_runs(context, cs) for x, _r in run]


def basis_matrix(k, p, ts):
    """B-spline basis values N_i,p(t) for each t (rows) on the knot vector k (clamped)."""
    k, ts = np.asarray(k, dtype=np.float64), np.asarray(ts, dtype=np.float64).reshape(-1)
    n = len(k) - p - 1
    out = np.zeros((len(ts), n))
    for at in range(0, len(ts), 1000):          # (all t of a block at once: a draft with 230 CVs took 25 s, 2026-12-26)
        t = ts[at:at + 1000, None]
        N = ((k[:-1] <= t) & (t < k[1:])).astype(np.float64)
        for q in range(1, p + 1):
            m = len(k) - q - 1
            up, down = k[q:q + m] - k[:m], k[q + 1:q + 1 + m] - k[1:1 + m]
            N = np.where(up > 0, (t - k[:m]) / np.where(up > 0, up, 1.0) * N[:, :m], 0.0) \
                + np.where(down > 0, (k[q + 1:q + 1 + m] - t) / np.where(down > 0, down, 1.0) * N[:, 1:m + 1], 0.0)
        out[at:at + 1000] = N[:, :n]
    end = ts >= k[-1]
    out[end] = 0.0
    out[end, n - 1] = 1.0
    return out


def match_knots(crv, ref):
    """Rebuild Curve > Match knots as Alias 2027.1 (alias_check/REBUILD_2027.md, exact): the reference's knots
    mapped onto the curve's own parameter range, the curve rebuilt on them by cv_space_fit (ends kept); the
    result takes the reference's degree and knot values."""
    if _is_periodic(crv):                      # closed curves: opened at their start, the shape kept
        crv = detach_periodic(crv, float(crv[1][crv[0]]))
    if _is_periodic(ref):
        ref = detach_periodic(ref, float(ref[1][ref[0]]))
    a, b = _domain(crv)
    ra, rb = _domain(ref)
    deg, kr = ref[0], [float(x) for x in ref[1]]
    knots = [a + (x - ra) / (rb - ra) * (b - a) for x in kr]
    r = cv_space_fit(crv, deg, knots)
    return (r[0], kr, r[2], r[3])


def fit_on_knots(crv, deg, knots, per_span=24):
    """Least-squares fit of the curve onto a clamped knot vector (same parameter range), ends kept.
    Returns (curve, largest deviation at the samples)."""
    sc = _sc()
    a, b = _domain(crv)
    ks = sorted(set(float(x) for x in crv[1][crv[0]:len(crv[1]) - crv[0]]) | set(float(x) for x in knots))
    us = []
    for lo, hi in zip(ks, ks[1:]):
        us += list(np.linspace(lo, hi, per_span, endpoint=False))
    us.append(b)
    us = np.array(us)
    pts = np.array([sc.curve_eval(crv, float(u), 0)[0] for u in us], dtype=np.float64)
    A = basis_matrix(knots, deg, us)
    n = A.shape[1]
    Q = np.zeros((n, 3))
    Q[0], Q[-1] = pts[0], pts[-1]
    if n > 2:
        rhs = pts - np.outer(A[:, 0], Q[0]) - np.outer(A[:, -1], Q[-1])
        Q[1:-1] = np.linalg.lstsq(A[:, 1:-1], rhs, rcond=None)[0]
    dev = float(np.linalg.norm(A @ Q - pts, axis=1).max())
    return (deg, [float(x) for x in knots], [tuple(map(float, q)) for q in Q], None), dev


def alias_remove_knot(deg, k, P, r):
    """Remove one copy of the interior knot k[r] (r: its last index) as Alias' Reduce spans does
    (alias_check/REBUILD_2027.md): the new CVs come from the knot removal recurrence run from the left only
    (Piegl & Tiller), and the error is the distance between the CV that recurrence gives at the end of the changed
    range and the old CV that must stay there. Returns (knots, points, error)."""
    u = k[r]
    s = sum(1 for x in k if abs(x - u) <= 1e-12)
    first, last = r - deg, r - s
    P = [np.asarray(q, dtype=float) for q in P]
    Q = {first - 1: P[first - 1]}
    for i in range(first, last + 1):
        a = (u - k[i]) / (k[i + deg + 1] - k[i])
        Q[i] = (P[i] - (1.0 - a) * Q[i - 1]) / a
    err = float(np.linalg.norm(Q[last] - P[last + 1]))
    return k[:r] + k[r + 1:], P[:first] + [Q[i] for i in range(first, last)] + P[last + 1:], err


def reduce_spans(crv, tol):
    """Alias Rebuild > Reduce spans (exact against Alias 2027.1): the interior knots are tried from the left; the
    first one whose removal error (alias_remove_knot) is within tol is removed, then the sweep starts again from
    the left, until no knot can go. Rational curves: knots removed by refitting while the curve stays within tol."""
    deg = crv[0]
    if crv[3] is not None and any(abs(float(w) - 1.0) > 1e-12 for w in crv[3]):
        return _reduce_spans_fitted(crv, tol)
    k = [float(x) for x in crv[1]]
    P = [np.asarray(p, dtype=float) for p in crv[2]]
    while True:
        for r in range(deg + 1, len(k) - deg - 1):
            if k[r + 1] == k[r]:
                continue
            k2, P2, err = alias_remove_knot(deg, k, P, r)
            if err <= tol:
                k, P = k2, P2
                break
        else:
            break
    # a repeated knot that could not go is raised to full multiplicity (Alias 2027.1: a double knot of a cubic
    # becomes triple, the shape unchanged)
    for x in sorted(set(k[deg + 1:len(k) - deg - 1])):
        while 1 < sum(1 for y in k if y == x) < deg:
            k, P = _insert_knot(deg, k, P, x)
    return (deg, k, [tuple(map(float, p)) for p in P], None)


def _insert_knot(deg, k, P, x):
    """One more copy of the knot x (Boehm); the shape is unchanged."""
    j = max(i for i in range(len(k) - 1) if k[i] <= x < k[i + 1])
    Q = []
    for i in range(len(P) + 1):
        if i <= j - deg:
            Q.append(P[i])
        elif i >= j + 1:
            Q.append(P[i - 1])
        else:
            a = (x - k[i]) / (k[i + deg] - k[i])
            Q.append(a * np.asarray(P[i], dtype=float) + (1.0 - a) * np.asarray(P[i - 1], dtype=float))
    return sorted(k + [x]), Q


def _reduce_spans_fitted(crv, tol):
    """Reduce spans of a rational curve: remove interior knots (refitted) while the curve stays within tol
    (the knot whose removal moves the curve least goes first)."""
    deg = crv[0]
    cur = (crv[0], [float(x) for x in crv[1]], crv[2], crv[3])     # (its weights kept: nothing removed gives the curve back)
    while True:
        k = cur[1]
        inner = sorted(set(k[deg + 1:len(k) - deg - 1]))
        best = None
        for x in inner:
            kk = list(k)
            kk.remove(x)
            cand, _d = fit_on_knots(cur, deg, kk)
            dev = curve_deviation(crv, cand)
            if dev <= tol and (best is None or dev < best[1]):
                best = (cand, dev)
        if best is None:
            return cur
        cur = best[0]


def curve_deviation(ref, crv, samples=24):
    """Largest distance from points of crv to the curve ref."""
    sc = _sc()
    return max(float(np.linalg.norm(np.array(sc.curve_closest(ref, tuple(p))[1]) - np.array(p)))
               for p in sc.curve_polyline(crv, samples))


def delete_multi_knots(crv):
    """Alias Rebuild > Del multi-knots (exact against Alias 2027.1): interior knots of multiplicity > 1 become
    simple; the new CVs by Rebuild's rule (cv_space_fit: both curves on the union of their knots, control points
    fitted). No tolerance."""
    deg, k = crv[0], [float(x) for x in crv[1]]
    inner = k[deg + 1:len(k) - deg - 1]
    single = sorted(set(inner))
    if len(single) == len(inner):
        return crv
    knots = k[:deg + 1] + single + k[len(k) - deg - 1:]
    return cv_space_fit(crv, deg, knots)


def _knot_union(ka, pa, kb, pb, p):
    """The knot vector of degree p holding both curves exactly: each interior knot with the larger of its
    multiplicities, a curve raised from degree q to p adding p - q to each of its interior knots."""
    a, b = float(ka[0]), float(ka[-1])
    eps = 1e-9 * max(b - a, 1.0)

    def mults(k, q):
        out = []
        for x in [float(v) for v in k[q + 1:len(k) - q - 1]]:
            if out and abs(out[-1][0] - x) <= eps:
                out[-1][1] += 1
            else:
                out.append([x, 1])
        return [(x, m + p - q) for x, m in out]

    merged = []
    for x, m in sorted(mults(ka, pa) + mults(kb, pb)):
        if merged and abs(merged[-1][0] - x) <= eps:
            merged[-1][1] = max(merged[-1][1], m)
        else:
            merged.append([x, m])
    inner = [x for x, m in merged for _ in range(min(m, p))]
    return [a] * (p + 1) + inner + [b] * (p + 1)


def _respace(ka, pa, kb, pb):
    """Matrix taking the CVs of a curve on (ka, pa) to its CVs on (kb, pb); exact when that space holds it
    (a finer knot vector and/or a higher degree): least squares at enough points in every span."""
    xs = sorted(set(float(x) for x in kb))
    ts = []
    for lo, hi in zip(xs, xs[1:]):
        ts += list(np.linspace(lo, hi, 2 * pb + 3, endpoint=False))
    ts.append(xs[-1])
    return np.linalg.lstsq(basis_matrix(kb, pb, ts), basis_matrix(ka, pa, ts), rcond=None)[0]


def cv_space_fit(crv, deg, knots):
    """Alias' rebuild onto new knots (Rebuild Curve > Uniform knots, measured exactly in Alias 2027.1,
    alias_check/REBUILD_2027.md): both the old and the new curve are written on the union of their knot vectors
    (at the higher degree) and the new CVs are the least-squares fit of those control points, ends kept.
    Exact against Alias for the same or a higher degree; for a lower degree the same construction is used
    (Alias differs by up to 3 mm on its test there). Rational curves: the old fit on samples (fit_on_knots)."""
    p0 = crv[0]
    if crv[3] is not None and any(abs(float(w) - 1.0) > 1e-12 for w in crv[3]):
        return fit_on_knots(crv, deg, knots)[0]
    k0 = [float(x) for x in crv[1]]
    knots = [float(x) for x in knots]
    p = max(p0, deg)
    U = _knot_union(k0, p0, knots, deg, p)
    P = np.asarray(crv[2], dtype=np.float64)
    target = _respace(k0, p0, U, p) @ P
    R = _respace(knots, deg, U, p)
    n = R.shape[1]
    Q = np.zeros((n, P.shape[1]))
    Q[0], Q[-1] = P[0], P[-1]
    if n > 2:
        rhs = target - np.outer(R[:, 0], Q[0]) - np.outer(R[:, -1], Q[-1])
        Q[1:-1] = np.linalg.lstsq(R[:, 1:-1], rhs, rcond=None)[0]
    return (deg, knots, [tuple(map(float, q)) for q in Q], None)


def periodic_spans(crv):
    """Spans of a curve: for a closed (periodic) one the spans of one period, not of its unrolled knot vector."""
    if _is_periodic(crv):
        return len(crv[2]) - crv[0]
    return max(len(set(float(x) for x in crv[1])) - 1, 1)


def uniform_rebuild_periodic(crv, degree, spans, per_span=40):
    """Alias Rebuild > Uniform knots on a closed (periodic) curve (alias_check/REBUILD_2027.md): the result stays
    periodic, `spans` spans on integer knots from the old start; the old period is mapped linearly onto the new
    one (Alias' anchor) and the CVs are the least-squares fit of the curve. Alias' exact rule is unknown: this comes
    within 0.41 mm (5 spans) / 0.16 mm (4) of Alias on its test curve; the same number of spans gives the curve back."""
    deg0, k0 = crv[0], [float(x) for x in crv[1]]
    a, b = k0[deg0], k0[-deg0 - 1]
    S, p = int(spans), int(degree)
    if S < p:
        raise ValueError(f"a closed curve of degree {p} needs at least {p} spans")
    if S == len(crv[2]) - deg0 and p == deg0 and all(abs((k0[i + 1] - k0[i]) - (b - a) / S) < 1e-12
                                                     for i in range(len(k0) - 1)):
        return crv
    knots = [a + j for j in range(-p, S + p + 1)]
    ss = np.linspace(a, a + S, S * per_span, endpoint=False)
    pts = np.array([_sc().curve_eval(crv, float(a + (s - a) * (b - a) / S), 0)[0] for s in ss])
    A = basis_matrix(knots, p, ss)
    F = A[:, :S].copy()
    F[:, :p] += A[:, S:S + p]                          # the wrapped CVs are the first p again
    Q = np.linalg.lstsq(F, pts, rcond=None)[0]
    Q = np.vstack([Q, Q[:p]])
    return (p, knots, [tuple(map(float, q)) for q in Q], None)


def uniform_rebuild(crv, degree, spans):
    """Alias Rebuild > Uniform knots: uniform knots over the same parameter range, Alias' fit of the control
    points on the union of the knots (cv_space_fit; exact against Alias 2027.1, alias_check/REBUILD_2027.md)."""
    a, b = _domain(crv)
    knots = [a] * (degree + 1) + [a + (b - a) * i / spans for i in range(1, spans)] + [b] * (degree + 1)
    return cv_space_fit(crv, degree, knots)


def curvature_rebuild(crv, tol, most):
    """Rebuild Curve > Curvature as Alias 2027.1 (alias_check/REBUILD_2027.md; knots and CVs to the printed digits
    on four tolerances): a cubic through points of the curve. The points start at the curve's two ends; each pass
    builds the cubic and bisects (in the curve's parameter) every segment over which the curve is farther than
    `tol` from it, until none is; more than `most` spans raise ValueError("Curvature rebuild failed").
    The cubic: the points Q_i plus one extra point a third into each end segment, chord-length parameters scaled
    to the curve's range, knots at the Q_i only, interpolated; then the second and second-last CVs are moved
    orthogonally onto the curve's end tangent lines (ends and end tangent directions kept)."""
    sc = _sc()
    a, b = _domain(crv)

    def at(t):
        return np.array(sc.curve_eval(crv, float(t), 0)[0], dtype=np.float64)

    def build(u):
        us = [u[0], u[0] + (u[1] - u[0]) / 3.0] + list(u[1:-1]) + [u[-1] - (u[-1] - u[-2]) / 3.0, u[-1]]
        P = np.array([at(t) for t in us])
        d = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
        par = a + (b - a) * d / d[-1]
        par[-1] = b
        kn = [float(par[0])] + [float(x) for x in par[2:-2]] + [float(par[-1])]
        K = [a] * 3 + kn + [b] * 3
        C = np.linalg.solve(basis_matrix(K, 3, list(np.clip(par, a, b))), P)
        for i, j, tu in ((1, 0, a), (-2, -1, b)):
            T = np.array(sc.curve_eval(crv, float(tu), 1)[1], dtype=np.float64)
            T /= np.linalg.norm(T)
            C[i] = C[j] + float((C[i] - C[j]) @ T) * T
        return (3, K, [tuple(map(float, q)) for q in C], None)

    u = [a, b]
    while True:
        new = build(u)
        dev = []
        for s0, s1 in zip(u[:-1], u[1:]):           # the segment's interior only (its end points not counted)
            dev.append(max(float(np.linalg.norm(np.array(sc.curve_closest(new, tuple(map(float, q)))[1]) - q))
                           for q in (at(t) for t in np.linspace(s0, s1, 41)[1:-1])))
        if max(dev) <= tol:
            return new
        nu = [u[0]]
        for i in range(len(u) - 1):
            if dev[i] > tol:
                nu.append(0.5 * (u[i] + u[i + 1]))
            nu.append(u[i + 1])
        if len(nu) - 1 > most:
            raise ValueError("Curvature rebuild failed")
        u = nu


class SURFCORE_OT_curve_rebuild(_Edit, bpy.types.Operator):
    """Rebuild Curve (Alias): Reduce spans removes knots while the curve stays within the tolerance;
    Del multi-knots makes repeated knots simple; Uniform knots refits with even knots (optionally a
    new number of spans and degree). Keep Originals leaves the old curve and makes a new one"""
    bl_idname = "surfcore.curve_rebuild"
    bl_label = "Rebuild Curve"
    rebuild_type: EnumProperty(name="Rebuild Type", items=[
        ("CURVATURE", "Curvature", "A cubic through points of the curve, more of them where it bends: segments "
                                   "farther than the Tolerance are halved"),
        ("REDUCE", "Reduce spans", "Remove knots while the curve stays within the tolerance"),
        ("DEL_MULTI", "Del multi-knots", "Repeated interior knots become simple"),
        ("UNIFORM", "Uniform knots", "Even knot spacing (and optionally new spans and degree)"),
        ("MATCH", "Match knots", "The degree and knot values of a reference curve: pick the curves, Enter, then "
                                 "the reference (as Alias); with no reference named the last picked curve is it")],
        default="REDUCE")
    reference: StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'},
                              description="Match knots: name of the curve whose knots the others take (Alias' "
                                          "second pick, after Go)")
    tolerance: FloatProperty(name="Tolerance", default=0.001, min=0.0, unit='LENGTH', precision=4,
                             description="Largest change of the curve (Alias default 1 mm)")
    change_cvs: BoolProperty(name="Change Number of CVs", default=False)
    spans: IntProperty(name="Number of Spans", default=3, min=1, max=500)
    change_degree: BoolProperty(name="Change Degree", default=False)
    degree: IntProperty(name="Degree", default=3, min=1, max=9)
    keep_originals: BoolProperty(name="Keep Originals", default=True,
                                 description="Keep the old curve; the result is a new curve (Alias default)")
    max_spans_type: EnumProperty(name="Max Spans Type", default="RELATIVE", items=[
        ("RELATIVE", "Relative", "At most Max Spans Factor times the curve's spans"),
        ("ABSOLUTE", "Absolute", "At most Max Spans Factor spans")])
    max_spans_factor: FloatProperty(name="Max Spans Factor", default=5.0, min=1.0, max=1000.0)
    chain_select: chain_select_prop()

    def sc_then_pick(self, context):
        """The pick wait's second step (prompts._prepare): after Enter, Match knots waits for the reference curve and
        runs when it is picked, as Alias 2027.1 ("Select a curve from which to get the knots/parameterization for
        rebuild."). None: no second step."""
        if self.rebuild_type == "MATCH" and not self.reference:
            return "pick the curve from which to get the knots / parameterization for the rebuild"
        return None

    def sc_second_picked(self, context, ob):
        from .curves import is_sc_curve
        if is_sc_curve(ob):
            self.reference = ob.name
            return True
        return False

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "rebuild_type")
        if self.rebuild_type == "CURVATURE":
            lay.prop(self, "tolerance")
            lay.prop(self, "max_spans_type")
            lay.prop(self, "max_spans_factor")
        if self.rebuild_type == "REDUCE":
            lay.prop(self, "tolerance")
        elif self.rebuild_type == "UNIFORM":
            lay.prop(self, "change_cvs")
            if self.change_cvs:
                lay.prop(self, "spans")
            lay.prop(self, "change_degree")
            if self.change_degree:
                lay.prop(self, "degree")
        lay.prop(self, "keep_originals")
        lay.prop(self, "chain_select")

    def execute(self, context):
        cs = self.curves(context)
        if not cs:
            return {'CANCELLED'}
        ref = rob = None
        if self.rebuild_type == "MATCH":
            rob = object_named(self.reference) if self.reference else None
            if rob is not None:          # Alias 2027.1: the curves, Go, then the reference (alias_check/REBUILD_2027.md)
                cs = [o for o in cs if o != rob]
                if not cs:
                    self.report({'WARNING'}, "Match knots: pick the curves to rebuild, Enter, then the curve whose "
                                             "knots they take")
                    return {'CANCELLED'}
                ref = world(rob)
            elif len(cs) < 2:
                self.report({'WARNING'}, "Match knots: pick the curves to rebuild, Enter, then the curve whose knots "
                                         "they take")
                return {'CANCELLED'}
            else:
                rob = cs[-1]
                ref, cs = world(rob), cs[:-1]
        if self.chain_select:            # each curve of the run rebuilt as if picked one by one
            cs = [o for o in chained(context, cs) if o != rob]
        made, msgs = [], []
        for o in cs:
            c = world(o)
            try:
                if ref is not None:
                    r = match_knots(c, ref)
                elif self.rebuild_type == "CURVATURE":
                    spans0 = periodic_spans(c)   # Alias: a closed curve counts its period's spans (it comes back open)
                    most = int(math.floor(self.max_spans_factor * (spans0 if self.max_spans_type == "RELATIVE"
                                                                   else 1) + 1e-9))
                    r = curvature_rebuild(c, self.tolerance, max(most, 1))
                elif self.rebuild_type == "REDUCE":
                    r = reduce_spans(c, self.tolerance)
                elif self.rebuild_type == "DEL_MULTI":
                    r = delete_multi_knots(c)
                else:
                    spans = self.spans if self.change_cvs else periodic_spans(c)
                    deg = self.degree if self.change_degree else c[0]
                    r = (uniform_rebuild_periodic(c, deg, spans) if _is_periodic(c)
                         else uniform_rebuild(c, deg, spans))
            except (ValueError, np.linalg.LinAlgError) as e:
                self.report({'WARNING'}, f"{o.name}: {e}")
                continue
            msgs.append(f"{o.name}: degree {r[0]}, {periodic_spans(r)} spans (was {periodic_spans(c)})")
            if self.keep_originals:
                made.append(new_curve(context, "rebuildCurve", r, o))       # Alias' name
            else:
                replace_curve(o, r)
                made.append(o)
        if not made:                     # every curve refused (warned above): no result, no undo step
            return {'CANCELLED'}
        _select(context, made)
        self.report({'INFO'}, "Rebuild: " + "; ".join(msgs))
        return {'FINISHED'}


class SURFCORE_OT_curve_reverse(_Edit, bpy.types.Operator):
    """Reverse curve direction"""
    bl_idname = "surfcore.curve_reverse"
    bl_label = "Reverse Curve"

    def execute(self, context):
        cs = self.curves(context)
        if not cs:
            return {'CANCELLED'}
        for o in cs:
            d, k, p, w = world(o)
            top = k[-1] + k[0]
            if COS_KEY_ in o:                  # a curve on surface: its (u, v) polyline turns with it
                import json
                cos = json.loads(o[COS_KEY_])
                cos["uv"] = cos.get("uv", [])[::-1]
                o[COS_KEY_] = json.dumps(cos)
            replace_curve(o, (d, [top - x for x in reversed(k)], list(reversed(p)), None if w is None else list(reversed(w))))
        return {'FINISHED'}


def end_span_length(crv, at_end, n=400):
    """Arc length of the curve's span at that end: Alias' Extend measures Percentage on it (alias_check/EXTEND_2027.md)."""
    deg, k = crv[0], [float(x) for x in crv[1]]
    ks = sorted(set(k[deg:len(k) - deg]))
    a, b = (ks[-2], ks[-1]) if at_end else (ks[0], ks[1])
    pts = np.array([_sc().curve_eval(crv, float(u), 0)[0] for u in np.linspace(a, b, n)])
    return float(np.linalg.norm(np.diff(pts, axis=0), axis=1).sum())


def extend_curve(crv, at_end, length, kind="EXTRAPOLATE", merge=True, span=None):
    """Alias Extend on a curve end. EXTRAPOLATE: the end span's polynomial carried on by `length` of arc
    (exact; checked in Alias, alias_check/EXTEND_2027.md); LINEAR: a straight line along the end tangent, merged as
    Alias 2027.1 does: one more span of the curve's degree (CVs at equal steps) after a full knot at the old end, the
    knots kept, the new span `span` long in the parameter (Alias: the length in centimetres).
    merge=False returns (curve unchanged, the extension as its own curve)."""
    sc = _sc()
    if length <= 0:
        return crv, None
    if kind == "EXTRAPOLATE":
        ext = sc.curve_extend(crv, at_end, length)
        if merge:
            return ext, None
        a, b = _domain(ext)
        p_old = sc.curve_eval(crv, _domain(crv)[1] if at_end else _domain(crv)[0], 0)[0]
        u, _q = sc.curve_closest(ext, tuple(p_old))
        left, right = sc.curve_split(ext, _norm_param(ext, u))
        piece = right if at_end else left
        k = [float(x) for x in piece[1]]
        lo, hi = k[piece[0]], k[-piece[0] - 1]
        # Alias 2027.1: the extension is a curve of its own on 0 .. 1 (alias_check/EXTEND_2027.md)
        return crv, (piece[0], [(x - lo) / (hi - lo) for x in k], piece[2], piece[3])
    a, b = _domain(crv)
    u = b if at_end else a
    p, d1 = sc.curve_eval(crv, u, 1)[:2]
    t = np.asarray(d1, dtype=np.float64)
    t = t / np.linalg.norm(t) * (1.0 if at_end else -1.0)
    q = np.asarray(p, dtype=np.float64) + t * length
    from .units import mm_per_unit
    span = length * mm_per_unit() / 10.0 if span is None else span
    if merge:
        deg, k, P, w = crv
        k = [float(x) for x in k]
        p = np.asarray(p, dtype=np.float64)
        steps = [tuple(map(float, p + t * length * i / deg)) for i in range(1, deg + 1)]
        P = [tuple(map(float, x)) for x in P]
        if at_end:
            return (deg, k[:-1] + [k[-1] + span] * (deg + 1), P + steps,
                    None if w is None else list(w) + [w[-1]] * deg), None
        # at the start (Alias 2027.1): the new span takes the curve's first parameter, the old knots move on by it
        return (deg, [k[0]] * (deg + 1) + [x + span for x in k[1:]], steps[::-1] + P,
                None if w is None else [w[0]] * deg + list(w)), None
    # Merge off (Alias 2027.1): a line of degree 1, its parameter as long as the extension in centimetres
    a, b = (tuple(map(float, x)) for x in ((p, q) if at_end else (q, p)))
    return crv, (1, [0.0, 0.0, span, span], [a, b], None)


class SURFCORE_OT_curve_extend(_Edit, bpy.types.Operator):
    """Extend (Alias Object Edit): continue a curve at the end nearer to where it was picked"""
    bl_idname = "surfcore.curve_extend"
    bl_label = "Extend"
    extend_type: EnumProperty(name="Extend Type", items=[
        ("LINEAR", "Linear", "A straight line along the end tangent"),
        ("EXTRAPOLATE", "Extrapolate", "The end span continued (its polynomial carried on)")], default="EXTRAPOLATE")
    merge: BoolProperty(name="Merge", default=True, description="The extension becomes part of the curve "
                                                                 "(off: a separate curve)")
    measurement: EnumProperty(name="Measurement", items=[("DISTANCE", "Distance", ""), ("PERCENTAGE", "Percentage", "")],
                              default="DISTANCE")
    length: FloatProperty(name="Distance", default=0.02, min=0.0, unit='LENGTH',
                          description="Arc length of the extension (Alias asks for it interactively)")
    percentage: FloatProperty(name="Percentage", default=10.0, min=0.0, max=1000.0, subtype='PERCENTAGE',
                              description="Of the end span's arc length (Alias)")
    end: EnumProperty(name="End", items=[("PICKED", "Nearer the pick", "The end nearer to where the curve was picked "
                                                                        "(the curve's end if unknown)"),
                                         ("END", "End", ""), ("START", "Start", ""), ("BOTH", "Both", "")],
                      default="PICKED")
    chain_select: chain_select_prop()

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "extend_type")
        lay.prop(self, "merge")
        lay.prop(self, "chain_select")
        lay.prop(self, "measurement")
        lay.prop(self, "length" if self.measurement == "DISTANCE" else "percentage")
        lay.prop(self, "end")

    def _extend(self, context, o, c, at_end, made):
        """One end of a curve extended; returns the curve."""
        # Alias: Percentage of the end span's arc length
        L = self.length if self.measurement == "DISTANCE" else end_span_length(c, at_end) * self.percentage / 100.0
        c, extra = extend_curve(c, at_end, L, self.extend_type, self.merge)
        if extra is not None:
            made.append(new_curve(context, o.name + " extension", extra, o))
        return c

    def _execute_chain(self, context, cs):
        """Chain Select: the run's free ends are extended, not its inner joints. End: Start / End of the run (it runs the
        picked curve's way), Both, or the free end nearer the pick (the run's end if unknown). Plain geometric
        meaning, not compared with Alias."""
        from .surftools import _pick_where
        sc = _sc()
        made = []
        for run, closed in chain_runs(context, cs):
            o0 = run[0][0]
            if closed or (len(run) == 1 and _is_periodic(world(o0))):
                self.report({'WARNING'}, f"{o0.name}: the chain is closed and has no end to extend")
                continue
            tips = [(run[0][0], run[0][1]), (run[-1][0], not run[-1][1])]      # (curve, at its end?) at the run's start, end
            pick = {"START": [0], "END": [1], "BOTH": [0, 1]}.get(self.end)
            if pick is None:
                where = next((_pick_where[x.name] for x, _r in run if x in cs and x.name in _pick_where), None)
                pick = [1]
                if where is not None:
                    pts = []
                    for x, at_end in tips:
                        c = world(x)
                        pts.append(np.array(sc.curve_eval(c, _domain(c)[1 if at_end else 0], 0)[0]))
                    w = np.array(where)
                    pick = [1 if np.linalg.norm(w - pts[1]) <= np.linalg.norm(w - pts[0]) else 0]
            todo = {}
            for i in pick:
                x, at_end = tips[i]
                todo.setdefault(x, []).append(at_end)
            for x, ends in todo.items():
                c = world(x)
                try:
                    for at_end in ends:
                        c = self._extend(context, x, c, at_end, made)
                    replace_curve(x, c)
                except ValueError as e:
                    self.report({'WARNING'}, f"{x.name}: {e}")
        if made:
            _select(context, made)
        return {'FINISHED'}

    def execute(self, context):
        from .surftools import _pick_where
        cs = self.curves(context)
        if not cs:
            return {'CANCELLED'}
        if self.chain_select:
            return self._execute_chain(context, cs)
        made = []
        for o in cs:
            c = world(o)
            if _is_periodic(c):
                self.report({'WARNING'}, f"{o.name} is closed and has no end to extend (open it first: Detach)")
                continue
            ends = {"END": [True], "START": [False], "BOTH": [True, False]}.get(self.end)
            if ends is None:
                where = _pick_where.get(o.name)
                at_end = True
                if where is not None:
                    a, b = _domain(c)
                    pa = np.array(_sc().curve_eval(c, a, 0)[0])
                    pb = np.array(_sc().curve_eval(c, b, 0)[0])
                    w = np.array(where)
                    at_end = np.linalg.norm(w - pb) <= np.linalg.norm(w - pa)
                ends = [at_end]
            try:
                for at_end in ends:
                    # Alias: Percentage of the end span's arc length
                    L = self.length if self.measurement == "DISTANCE" else end_span_length(c, at_end) * self.percentage / 100.0
                    c, extra = extend_curve(c, at_end, L, self.extend_type, self.merge)
                    if extra is not None:
                        made.append(new_curve(context, o.name + " extension", extra, o))
                replace_curve(o, c)
            except ValueError as e:
                self.report({'WARNING'}, f"{o.name}: {e}")
        if made:
            _select(context, made)
        return {'FINISHED'}


def _side(n, t):
    """The offset direction at a point: n x t made a unit vector, so the offset is the full distance within the plane
    square to n also where the curve leaves that plane (Offset Plane X / Y / Z / View / Picked on a 3D curve; Alias
    2027.1: 5 mm in the plane, alias_check/OFFSET_2027.md). For a curve lying in that plane n x t is a unit vector
    already."""
    w = np.cross(n, t)
    L = float(np.linalg.norm(w))
    return w / L if L > 1e-300 else w


def _tangent(crv, u):
    """Unit tangent of a curve at u."""
    t = np.asarray(_sc().curve_eval(crv, float(u), 1)[1], dtype=np.float64)
    L = float(np.linalg.norm(t))
    return t / L if L > 1e-300 else t


def offset_fit(crv, dist, normal, tol, mode="AUTOMATIC", degree=3, spans=1, max_spans=False, piece=None):
    """Planar offset as Alias' Curve & COS Offset (Automatic), alias_check/OFFSET_2027.md. Each span of the
    result covers a parameter interval of the original (its 'breaks', at first the original's knots); it is
    sampled at equal steps of the original's parameter (offsetrule.sample_count), the samples being the exact offset
    points; their parameters on the result add up the steps scaled by the speed ratio (offset chord / original
    chord), and the result's knots are those parameters at the breaks; the CVs are offsetrule.end_weighted_fit.
    While the worst sample is more than tol from the true offset one break is added where offsetrule.next_break
    puts it (173 of 184 recorded breaks of Alias 2027.1 within 1e-5 of the parameter).
    A rational curve's offset is rational (Alias 2027.1): the original's weights with the breaks inserted, the points
    fitted with them (an arc's offset is the exact arc, one span).
    max_spans (Alias' Explicit "Max"): Automatic with the given degree and at most `spans` spans, the closest result
    met on the way (Alias: Max 5 gives the 4-span curve where 5 spans are worse).
    mode "ORIGINAL" (Alias' Offset Mode Original): the original's spans only, no splits and no tolerance;
    mode "EXPLICIT": the given degree and number of spans, the breaks evenly spaced in the original's parameter.
    piece (lo, hi, u0): fit only the original's interval lo .. hi (an offset piece between cusps, offset_pieces),
    its parameters starting at u0 (Alias chains them: each piece starts where the previous one ends).
    A curve leaving the offset plane (Offset Plane X / Y / Z ... on a 3D curve) is measured from its exact offset.
    Returns (curve, spans, deviation)."""
    from . import offsetrule as rule
    from .units import mm_per_unit
    sc = _sc()
    deg = crv[0]
    a, b = _domain(crv)
    u_start = a
    full = (a, b)
    if piece is not None:
        a, b, u_start = (float(x) for x in piece)
    n = np.asarray(normal, dtype=np.float64)
    n = n / np.linalg.norm(n)
    mm = 1.0 / mm_per_unit()

    def at(u, m=2):
        return [np.asarray(x, dtype=np.float64) for x in sc.curve_eval(crv, min(max(float(u), full[0]), full[1]), m)[:m + 1]]

    def exact(u):
        p, t = at(u, 1)
        return p, p + dist * _side(n, t / np.linalg.norm(t))

    def moved(u):
        """The exact offset with its 1st and 2nd derivative (the in-plane unit normal n x C' / |n x C'|)."""
        p, d1, d2, d3 = at(u, 3)
        w, w1, w2 = np.cross(n, d1), np.cross(n, d2), np.cross(n, d3)
        L = max(float(np.linalg.norm(w)), 1e-300)
        L1 = float(w @ w1) / L
        L2 = (float(w1 @ w1) + float(w @ w2) - L1 * L1) / L
        return (p + dist * w / L, d1 + dist * (w1 / L - w * L1 / L ** 2),
                d2 + dist * (w2 / L - 2 * w1 * L1 / L ** 2 - w * L2 / L ** 2 + 2 * w * L1 ** 2 / L ** 3))

    def fit(breaks):
        ns = rule.sample_count(len(breaks) - 1, rdeg)
        ts = [breaks[0]]
        for lo, hi in zip(breaks, breaks[1:]):
            ts += list(np.linspace(lo, hi, ns + 1)[1:])
        ts = np.array(ts)
        CO = [exact(u) for u in ts]
        C = np.array([c for c, _o in CO])
        O = np.array([o for _c, o in CO])
        dc = np.linalg.norm(np.diff(C, axis=0), axis=1)
        do = np.linalg.norm(np.diff(O, axis=0), axis=1)
        ratio = np.where(dc > 1e-300, do / np.maximum(dc, 1e-300), 1.0)
        us = u_start + np.concatenate([[0.0], np.cumsum(np.diff(ts) * ratio)])
        ku = list(us[::ns])
        W = None
        if crv[3] is not None and piece is None and rdeg == deg:
            m = [max(1, sum(1 for y in crv[1] if abs(float(y) - x) < 1e-12)) for x in breaks[1:-1]]     # (repeated knots stay)
            W = rule.weights_on(deg, crv[1], np.asarray(crv[3], dtype=np.float64)[:, None],
                                [breaks[0]] * (deg + 1) + [x for x, r in zip(breaks[1:-1], m) for _ in range(r)] + [breaks[-1]] * (deg + 1))
        if W is not None:
            knots = [ku[0]] * (deg + 1) + [x for x, r in zip(ku[1:-1], m) for _ in range(r)] + [ku[-1]] * (deg + 1)
            W = W[:, 0]
            N = basis_matrix(knots, deg, us) * W
            Q = rule.end_weighted_fit(N / N.sum(axis=1)[:, None], O)
        else:
            knots = [ku[0]] * rdeg + ku + [ku[-1]] * rdeg
            Q = rule.end_weighted_fit(basis_matrix(knots, rdeg, us), O)
        res = (rdeg, [float(x) for x in knots], [tuple(map(float, q)) for q in Q], None if W is None else [float(x) for x in W])

        def R(u):
            D = [np.asarray(x, dtype=np.float64) for x in sc.curve_eval(res, min(max(float(u), ku[0]), ku[-1]), 2)[:3]]
            return D + [np.zeros(3)] * (3 - len(D))
        return res, ts, us, R, np.array([dev.foot(R(u)[0], t)[0] for u, t in zip(us, ts)])

    plane = max(abs(float(np.dot(_tangent(crv, u), n))) for u in np.linspace(a, b, 64)) <= 1e-7
    dev = rule.Deviation(at, dist, full[0], full[1], None if plane else moved)
    rdeg = deg
    breaks = sorted(set(float(x) for x in crv[1][deg:len(crv[1]) - deg]))
    if piece is not None:
        eps = 1e-9 * max(abs(b - a), 1e-300)
        breaks = [a] + [x for x in breaks if a + eps < x < b - eps] + [b]
    cap = rule.MAX_SPANS
    if mode == "EXPLICIT":
        rdeg = max(1, int(degree))
        if max_spans:
            cap = max(1, int(spans))
        else:
            breaks = [float(x) for x in np.linspace(a, b, max(1, int(spans)) + 1)]
    min_len = MIN_SPAN[0] if MIN_SPAN[0] is not None else rule.MIN_SPAN_MM * mm
    min_len = max(min_len, 1e-3 * mm)
    g = math.sqrt(0.6)                      # the original's length by 3-point Gauss quadrature, per knot span
    ks = sorted(set(float(x) for x in crv[1][deg:len(crv[1]) - deg]))

    def length(lo, hi):
        c, h = 0.5 * (lo + hi), 0.5 * (hi - lo)
        return abs(h) * sum(w * float(np.linalg.norm(at(c + h * x, 1)[1]))
                            for x, w in ((-g, 5 / 9), (0.0, 8 / 9), (g, 5 / 9)))

    def gap(s):
        i = min(max(int(np.searchsorted(ks, s, side="right")) - 1, 0), len(ks) - 2)
        return min_len * (ks[i + 1] - ks[i]) / max(length(ks[i], ks[i + 1]), 1e-300)

    best = None
    while True:
        res, ts, us, R, e = fit(breaks)
        count = len(breaks) - 1
        if mode == "ORIGINAL" or (mode == "EXPLICIT" and not max_spans):
            return res, count, float(np.abs(e).max())
        top, s = rule.next_break(breaks, ts, us, e, R, dev, tol, rule.SMALL_MM * mm, gap, length, min_len, rdeg)
        if best is None or top < best[2]:
            best = (res, count, top)
        if top <= tol:
            return res, count, top
        if s is None or count >= cap:
            return best
        breaks = sorted(breaks + [float(s)])


MIN_SPAN = [None]   # Alias' Min. Spans Length (scene units) for offset_fit, set around a run; None: its default 0.1 mm


class min_span_length:
    """with min_span_length(v): offset_fit keeps its breaks at least v (along the original) apart."""
    def __init__(self, v):
        self.v = None if v is None else float(v)

    def __enter__(self):
        self.old = MIN_SPAN[0]
        MIN_SPAN[0] = self.v

    def __exit__(self, *exc):
        MIN_SPAN[0] = self.old
        return False


LOOP_MIN_PARAM = 0.0974     # Cut Curve Loops: smallest loop cut (fitted to Alias 2027.1, see offset_pieces)


def offset_cusps(crv, dist, normal, per_span=96):
    """Parameters where the exact offset of a curve has a cusp: 1 - dist * k = 0, k the signed curvature as seen along
    the normal (positive when the curve turns toward the offset side n x t)."""
    sc = _sc()
    n = np.asarray(normal, dtype=np.float64)
    n = n / np.linalg.norm(n)
    deg = crv[0]
    ks = sorted(set(float(x) for x in crv[1][deg:len(crv[1]) - deg]))

    def f(u):
        _p, d1, d2 = (np.asarray(x, dtype=np.float64) for x in sc.curve_eval(crv, float(u), 2)[:3])
        sp = float(np.linalg.norm(np.cross(n, d1)))
        if sp < 1e-300:
            return 1.0
        return 1.0 - dist * float(np.dot(np.cross(d1, d2), n)) / sp ** 3

    ts = np.unique(np.concatenate([np.linspace(lo, hi, per_span + 1) for lo, hi in zip(ks, ks[1:])]))
    d1, d2 = np.moveaxis(dense.along(crv, ts, 2)[:, 1:], 1, 0)
    sp = np.sqrt((np.cross(n, d1) ** 2).sum(axis=1))
    flat = sp < 1e-300
    vs = np.where(flat, 1.0, 1.0 - dist * (np.cross(d1, d2) * n).sum(axis=1) / np.where(flat, 1.0, sp) ** 3).tolist()
    out = []
    for i in range(len(ts) - 1):
        if (vs[i] > 0) != (vs[i + 1] > 0):
            lo, hi, flo = float(ts[i]), float(ts[i + 1]), vs[i]
            for _ in range(60):
                mid = 0.5 * (lo + hi)
                fm = f(mid)
                if (fm > 0) == (flo > 0):
                    lo, flo = mid, fm
                else:
                    hi = mid
            out.append(0.5 * (lo + hi))
    return out


def _offset_crossing(crv, dist, normal, A, B, m=400):
    """(s, u): where the exact offset over the original's interval A crosses the one over B (s in A, u in B), the
    crossing nearest A's end; None if they do not cross."""
    sc = _sc()
    n = np.asarray(normal, dtype=np.float64)
    n = n / np.linalg.norm(n)

    def op(ts):
        out = []
        for u in ts:
            p, d1 = (np.asarray(x, dtype=np.float64) for x in sc.curve_eval(crv, float(u), 1)[:2])
            out.append(p + dist * _side(n, d1))
        return np.array(out)

    ta, tb = np.linspace(A[0], A[1], m + 1), np.linspace(B[0], B[1], m + 1)
    PA, PB = op(ta), op(tb)
    # 2D in the plane
    e1 = PA[-1] - PA[0] if np.linalg.norm(PA[-1] - PA[0]) > 1e-12 else np.array([1.0, 0.0, 0.0])
    e1 = e1 - np.dot(e1, n) * n
    e1 = e1 / np.linalg.norm(e1)
    e2 = np.cross(n, e1)
    a2 = np.stack([PA @ e1, PA @ e2], axis=1)
    b2 = np.stack([PB @ e1, PB @ e2], axis=1)
    b0, bd = b2[:-1], np.diff(b2, axis=0)
    for i in range(m - 1, -1, -1):
        d1 = a2[i + 1] - a2[i]
        den = d1[0] * bd[:, 1] - d1[1] * bd[:, 0]
        ok = np.abs(den) > 1e-300
        w = b0 - a2[i]
        with np.errstate(divide="ignore", invalid="ignore"):
            s = (w[:, 0] * bd[:, 1] - w[:, 1] * bd[:, 0]) / den
            u = (w[:, 0] * d1[1] - w[:, 1] * d1[0]) / den
        hit = np.where(ok & (s >= 0) & (s <= 1) & (u >= 0) & (u <= 1))[0]
        if len(hit):
            j = int(hit[-1])
            s0 = float(ta[i] + s[j] * (ta[i + 1] - ta[i]))
            u0 = float(tb[j] + u[j] * (tb[j + 1] - tb[j]))
            s1, u1 = _exact_offset_meet(crv, crv, s0, u0, dist, n)
            if A[0] <= s1 <= A[1] and B[0] <= u1 <= B[1]:
                return s1, u1
            return s0, u0
    return None


def offset_pieces(crv, dist, normal, cut_loops=False):
    """The original's parameter intervals of the offset's pieces (Alias 2027.1, alias_check/OFFSET_2027.md): the
    offset is split at its cusps (an offset larger than the curve's radius turns back), each piece one curve.
    Cut Curve Loops: where the pieces before and after a turned-back piece cross, both are cut at the exact
    crossing and the loop (the turned-back piece) is left out; Alias cuts only loops whose ends lie at least
    ~0.0974 of the original's parameter range from the cusps (fitted on two curves: 0.0969 not cut, 0.0978 cut;
    no geometric rule found)."""
    a, b = _domain(crv)
    cs = offset_cusps(crv, dist, normal)
    br = [a] + cs + [b]
    pieces = [[lo, hi] for lo, hi in zip(br, br[1:])]
    if cut_loops:
        i = 0
        while i + 2 < len(pieces):
            A, M, B = pieces[i], pieces[i + 1], pieces[i + 2]
            x = _offset_crossing(crv, dist, normal, A, B)
            if x is not None and min(M[0] - x[0], x[1] - M[1]) >= LOOP_MIN_PARAM * (b - a):
                A[1], B[0] = x
                del pieces[i + 1]
            i += 1
    return [tuple(pc) for pc in pieces]


def offset_cv_mode(crv, dist, normal, rel_tol=1e-4, max_iter=500):
    """Alias' Offset Mode CV Offset (alias_check/OFFSET_2027.md): the original's degree and knots, the CVs moved so
    that the result's point at each CV's Greville parameter lies at the offset distance from the original (measured
    at its foot point there). Start: every CV moved by the distance along the normal at its Greville parameter, the
    2nd and 2nd-last CVs onto the exact offset's end tangent lines (they then only slide along them); the ends are
    the exact offset ends. Then Jacobi steps: each interior CV moves by its error / sqrt(N_i(g_i)) (its own basis
    function at its Greville parameter) along the foot point's normal; at least one step, stopping when the error
    of the CVs other than the 2nd / 2nd-last is below rel_tol * distance (Alias' tolerance does not enter). Gives
    Alias 2027.1's CVs within 6e-5 mm on its three test curves at 5 and 10 mm (rule found 2026-12-08).
    Returns (curve, spans, deviation from the true offset)."""
    sc = _sc()
    deg, kn, P0 = crv[0], [float(x) for x in crv[1]], np.asarray(crv[2], dtype=np.float64)
    m = len(P0)
    n = np.asarray(normal, dtype=np.float64)
    n = n / np.linalg.norm(n)
    g = [sum(kn[i + 1:i + deg + 1]) / deg for i in range(m)]
    Ng = [float(basis_matrix(kn, deg, [g[i]])[0][i]) for i in range(m)]

    def frame(u):
        p, d1 = sc.curve_eval(crv, float(u), 1)[:2]
        t = np.asarray(d1, dtype=np.float64)
        t = t / np.linalg.norm(t)
        return np.asarray(p, dtype=np.float64), t, _side(n, t)

    Q = P0.copy()
    for i in range(m):
        _p, _t, nn = frame(g[i])
        Q[i] = P0[i] + dist * nn
    p0, t0, n0 = frame(g[0])
    p1, t1, n1 = frame(g[-1])
    Q[0], Q[-1] = p0 + dist * n0, p1 + dist * n1
    ends = m > 3
    if ends:
        Q[1] = Q[0] + np.dot(Q[1] - Q[0], t0) * t0
        Q[-2] = Q[-1] + np.dot(Q[-2] - Q[-1], t1) * t1
    tol = rel_tol * abs(dist)
    for it in range(max_iter + 1):
        cur = (deg, kn, [tuple(map(float, q)) for q in Q], crv[3])
        new = Q.copy()
        err = 0.0
        for i in range(1, m - 1):
            p = np.asarray(sc.curve_eval(cur, float(g[i]), 0)[0], dtype=np.float64)
            tf = float(sc.curve_closest(crv, tuple(p))[0])
            c, _t, nn = frame(tf)
            e = dist - float(np.dot(p - c, nn))
            if not (ends and i in (1, m - 2)):
                err = max(err, abs(e))
            v = e / np.sqrt(max(Ng[i], 1e-12)) * nn
            if ends and i == 1:
                v = np.dot(v, t0) * t0
            elif ends and i == m - 2:
                v = np.dot(v, t1) * t1
            new[i] = Q[i] + v
        if it >= 1 and err < tol:
            break
        Q = new
    res = (deg, kn, [tuple(map(float, q)) for q in Q], crv[3])
    ks = sorted(set(kn[deg:len(kn) - deg]))
    dev = 0.0                      # as Automatic reports it: the distance to the original against the offset
    for lo, hi in zip(ks, ks[1:]):
        for u in np.linspace(lo, hi, 25):
            p = np.array(sc.curve_eval(res, float(u), 0)[0])
            q = np.array(sc.curve_closest(crv, tuple(p))[1])
            dev = max(dev, abs(float(np.linalg.norm(p - q)) - abs(dist)))
    return res, len(ks) - 1, dev


def offset_curve(c, d, nrm, tol, mode="AUTOMATIC", degree=3, spans=1, max_spans=False):
    """(offset curve, report) of a world-space curve: the tolerance fit for clamped curves, else the core's.
    Explicit mode: degree > 0 is Alias' Degree Explicit; degree < 0 is Degree Min -degree: the original's degree,
    raised to -degree when lower (Alias 2027.1: Min 1 / 2 on a cubic gives 3, Min 5 gives 5; Min 1 on a degree-2
    curve gives 2, Min 3 gives 3)."""
    from .curves import _clamped
    if degree < 0:
        degree = max(-int(degree), int(c[0]))
    if _clamped(c[0], c[1]) and mode == "CV":
        r, n, dev = offset_cv_mode(c, d, nrm)
        return r, f"{n} span(s), deviation {{mm}} mm|{dev}"
    if _clamped(c[0], c[1]):
        r, n, dev = offset_fit(c, d, nrm, tol, mode=mode, degree=degree, spans=spans, max_spans=max_spans)
        return r, f"{n} span(s), deviation {{mm}} mm|{dev}"
    return _sc().curve_offset(c, d, nrm), ""


def _offset_at_corners(c, d, nrm, tol, mode, degree, spans, max_spans, restore, blend, g2):
    """[(curve, report)] for a curve with corners, as Alias 2027.1 (alias_check/OFFSET_2027.md): a polyline keeps its
    corners sharp; else the parts between the corners are offset like connected curves: inside a corner separate curves
    trimmed where they cross, outside one curve with Alias' blend round the corner. None without corners."""
    from . import objoffset as oo
    at = oo.corners(c)
    if not at:
        return None
    if c[0] == 1:
        r, _note = oo.build_curves(c, {"distance": d, "axis": [-float(x) for x in nrm], "split": tol})
        return [(_map_knots(x, 0.0, 1.0), f"{len(x[2]) - 1} span(s), deviation {{mm}} mm|0.0") for x in r]
    runs = []
    for crv, _idx, kind in offset_chain(oo._segments(c, at), d, nrm, tol, restore, blend, False, mode, degree, spans,
                                        max_spans, blend_g2=g2):
        if kind == "blend":
            runs[-1] += [_map_knots(crv, 0.0, 1.0), None]
        elif runs and runs[-1][-1] is None:
            runs[-1][-1] = crv
        else:
            runs.append([crv])
    out = []
    for r in runs:
        r = [x for x in r if x is not None]
        deg = max(x[0] for x in r)
        crv = oo._join([_sc().curve_change_degree(x, deg)[0] if x[0] < deg else x for x in r])
        n = len(set(crv[1])) - 1
        out.append((crv, f"{n} span(s), in {len(runs)} curve(s) between the corners, tolerance {{mm}} mm|{tol}"))
    return out


def offset_curve_pieces(c, d, nrm, tol, mode="AUTOMATIC", degree=3, spans=1, max_spans=False, cut_loops=False,
                        restore=True, blend=True, g2=False):
    """[(curve, report)]: the offset as offset_curve, split at its cusps (Automatic mode, clamped curves; Alias
    2027.1), with Cut Curve Loops the loops cut away; a curve with corners as _offset_at_corners."""
    from .curves import _clamped
    if mode in ("AUTOMATIC", "EXPLICIT") and _clamped(c[0], c[1]):
        r = _offset_at_corners(c, d, nrm, tol, mode, degree, spans, max_spans, restore, blend, g2)
        if r is not None:
            return r
    if mode != "AUTOMATIC" or not _clamped(c[0], c[1]):
        return [offset_curve(c, d, nrm, tol, mode, degree, spans, max_spans)]
    pieces = offset_pieces(c, d, nrm, cut_loops)
    if len(pieces) == 1:
        return [offset_curve(c, d, nrm, tol, mode, degree, spans, max_spans)]
    out, u0 = [], _domain(c)[0]
    for lo, hi in pieces:
        r, n, dev = offset_fit(c, d, nrm, tol, piece=(lo, hi, u0))
        u0 = float(r[1][-1])
        out.append((r, f"{n} span(s), deviation {{mm}} mm|{dev}"))
    return out


def note_mm(note, mm_per_unit):
    return f"{float(note.split('|')[1]) * mm_per_unit:.4f}"


def picked_vector_axis(name):
    """The direction of a construction vector object (its arrow, local Z); ValueError when there is none."""
    ob = object_named(name or "")
    if ob is None or ob.get("sc_construction") != "VECTOR":
        raise ValueError("Picked Vector: give the name of a construction vector")
    return tuple(map(float, ob.matrix_world.col[2][:3]))


def _history_normal(spec):
    """The offset plane's normal for history: the first run's, or with Offset Plane Picked the construction
    vector's present direction (same side as the first run's) while it exists."""
    n0 = np.array(spec["normal"], dtype=np.float64)
    if spec.get("plane") == "PICKED":
        try:
            n = np.array(picked_vector_axis(spec.get("vector")), dtype=np.float64)
            return n if float(np.dot(n, n0)) >= 0 else -n
        except ValueError:
            pass
    return n0


def update_offset_build(ob, spec):
    """History of Curve & COS Offset: offset the original again; the plane's normal keeps the side of the
    first run (a best-fit normal's sign is arbitrary)."""
    src = object_named(spec["curves"][0])
    if src is None:
        raise ValueError("the original curve is missing")
    c = world(src)
    n0 = _history_normal(spec)
    fixed = spec.get("plane", "AUTO") != "AUTO"          # Offset Plane X / Y / Z / View: the first run's normal
    n = np.array(_plane_normal(c, None) if _is_planar(c) and not fixed else n0, dtype=np.float64)
    if float(np.dot(n, n0)) < 0:
        n = -n
    from .offsetrule import RULE, old_rule
    with min_span_length(spec.get("min_span")), old_rule(spec.get("rule") != RULE):
        res = offset_curve_pieces(c, spec["distance"], tuple(map(float, n)), spec.get("tol", 1e-4),
                                  spec.get("mode", "AUTOMATIC"), spec.get("degree", 3), spec.get("spans", 1),
                                  spec.get("spans_type", "EXPLICIT") == "MAX", spec.get("cut_loops", False),
                                  spec.get("restore", True), spec.get("blend", True), spec.get("g2", False))
    k = spec.get("piece", 0)
    if k >= len(res):
        raise ValueError(f"the offset has {len(res)} piece(s) now (this was number {k + 1})")
    replace_curve(ob, res[k][0])


def update_offset_chain_build(ob, spec):
    """History of Curve & COS Offset of connected curves: the whole chain offset again (Restore Connection, Blend,
    Attach as at the first run) and this piece (its kind and inputs) taken from the result."""
    srcs = [object_named(n) for n in spec["curves"]]
    if any(s is None for s in srcs):
        raise ValueError("an original curve is missing")
    crvs = [world(s) for s in srcs]
    allp = [p for c in crvs for p in c[2]]
    n0 = _history_normal(spec)
    pc = (3, [], allp, None)
    fixed = spec.get("plane", "AUTO") != "AUTO"
    n = np.array(_plane_normal(pc, None) if _is_planar(pc) and not fixed else n0, dtype=np.float64)
    if float(np.dot(n, n0)) < 0:
        n = -n
    from .offsetrule import RULE, old_rule
    with min_span_length(spec.get("min_span")), old_rule(spec.get("rule") != RULE):
        res = offset_chain(crvs, spec["distance"], tuple(map(float, n)), spec.get("tol", 1e-4),
                           spec.get("restore", True), spec.get("blend", True), spec.get("attach", False),
                           spec.get("mode", "AUTOMATIC"), spec.get("degree", 3), spec.get("spans", 1),
                           spec.get("spans_type", "EXPLICIT") == "MAX", blend_g2=spec.get("g2", False),
                           keep=spec.get("keep", False))
    for crv, idx, kind in res:
        if kind == spec["kind"] and list(idx) == list(spec["idx"]):
            replace_curve(ob, crv)
            return
    raise ValueError("this piece is no longer part of the offset (e.g. a blend where the offsets now cross)")


def _is_planar(crv):
    pts = np.array(crv[2], dtype=np.float64)
    if len(pts) < 3:
        return False
    _u, s, _vt = np.linalg.svd(pts - pts.mean(axis=0))
    return len(s) >= 2 and s[1] > 1e-9 * max(s[0], 1e-300)


def _reverse(c):
    deg, k, P, w = c
    a, b = float(k[0]), float(k[-1])
    return (deg, [a + b - float(x) for x in reversed(k)], list(reversed(P)), None if w is None else list(reversed(w)))


def offset_chains(curves, tol):
    """The curves joined end to end (ends within tol) as chains: ([(index, reversed), ...], closed), each chain
    oriented so that every curve runs on from the one before it."""
    sc = _sc()
    ends = []
    for c in curves:
        a, b = _domain(c)
        ends.append((np.array(sc.curve_eval(c, a, 0)[0]), np.array(sc.curve_eval(c, b, 0)[0])))
    used = [False] * len(curves)

    def partner(p, skip):
        for j in range(len(curves)):
            if used[j] or j == skip:
                continue
            if np.linalg.norm(ends[j][0] - p) <= tol:
                return j, False
            if np.linalg.norm(ends[j][1] - p) <= tol:
                return j, True
        return None

    chains = []
    for s in range(len(curves)):
        if used[s]:
            continue
        used[s] = True
        chain = [(s, False)]
        while True:                                  # on from the last curve's far end
            i, r = chain[-1]
            q = partner(ends[i][0 if r else 1], i)
            if q is None:
                break
            used[q[0]] = True
            chain.append(q)
        while True:                                  # back from the first curve's start
            i, r = chain[0]
            q = partner(ends[i][1 if r else 0], i)
            if q is None:
                break
            used[q[0]] = True
            chain.insert(0, (q[0], not q[1]))
        i0, r0 = chain[0]
        i1, r1 = chain[-1]
        closed = len(chain) > 1 and np.linalg.norm(ends[i0][1 if r0 else 0] - ends[i1][0 if r1 else 1]) <= tol
        chains.append((chain, closed))
    return chains


def _meet(A, B, ua, ub, tol, iters=60):
    """Parameters where curves A and B cross (Gauss-Newton from ua, ub), or None when they do not meet."""
    sc = _sc()
    a0, a1 = _domain(A)
    b0, b1 = _domain(B)
    r = None
    for _ in range(iters):
        pa, da = [np.array(x) for x in sc.curve_eval(A, ua, 1)[:2]]
        pb, db = [np.array(x) for x in sc.curve_eval(B, ub, 1)[:2]]
        r = pa - pb
        J = np.stack([da, -db], axis=1)
        step = np.linalg.lstsq(J, -r, rcond=None)[0]
        ua = min(max(ua + float(step[0]), a0), a1)
        ub = min(max(ub + float(step[1]), b0), b1)
        if abs(step[0]) < 1e-14 * max(a1 - a0, 1.0) and abs(step[1]) < 1e-14 * max(b1 - b0, 1.0):
            break
    pa = np.array(sc.curve_eval(A, ua, 0)[0])
    pb = np.array(sc.curve_eval(B, ub, 0)[0])
    return (ua, ub) if np.linalg.norm(pa - pb) <= tol else None


def _exact_offset_meet(CA, CB, u, v, d, nrm, iters=40):
    """Parameters on the originals CA, CB where their exact offsets (by d, to the side n x t) cross."""
    sc = _sc()
    n = np.asarray(nrm, dtype=np.float64)
    n = n / np.linalg.norm(n)
    ca0, ca1 = _domain(CA)
    cb0, cb1 = _domain(CB)

    def op(c, t):
        p, dt = [np.array(x) for x in sc.curve_eval(c, t, 1)[:2]]
        return p + d * _side(n, dt)

    for _ in range(iters):
        r = op(CA, u) - op(CB, v)
        ha, hb = 1e-7 * (ca1 - ca0), 1e-7 * (cb1 - cb0)
        ja = (op(CA, min(u + ha, ca1)) - op(CA, max(u - ha, ca0))) / (min(u + ha, ca1) - max(u - ha, ca0))
        jb = (op(CB, min(v + hb, cb1)) - op(CB, max(v - hb, cb0))) / (min(v + hb, cb1) - max(v - hb, cb0))
        step = np.linalg.lstsq(np.stack([ja, -jb], axis=1), -r, rcond=None)[0]
        u = min(max(u + float(step[0]), ca0), ca1)
        v = min(max(v + float(step[1]), cb0), cb1)
        if abs(step[0]) < 1e-13 * (ca1 - ca0) and abs(step[1]) < 1e-13 * (cb1 - cb0):
            break
    return u, v


def offset_blend_g1(p0, t0, p3, t3):
    """Alias' G1 blend between two offset ends (Curve & COS Offset, Blend G1): a cubic Bezier whose tangent lengths
    are c (2 - cos a) / 3 at each end (c the chord, a the angle between the chord and that end's tangent; exact on
    Alias 2027.1's blends at 10 .. 170 degrees and on a curved end, alias_check/offset_chain_2027.json)."""
    p0, p3 = np.asarray(p0, dtype=np.float64), np.asarray(p3, dtype=np.float64)
    t0 = np.asarray(t0, dtype=np.float64) / np.linalg.norm(t0)
    t3 = np.asarray(t3, dtype=np.float64) / np.linalg.norm(t3)
    ch = p3 - p0
    c = float(np.linalg.norm(ch))
    e = ch / c
    a0 = c * (2.0 - float(np.dot(t0, e))) / 3.0
    a1 = c * (2.0 - float(np.dot(t3, e))) / 3.0
    P = [p0, p0 + a0 * t0, p3 - a1 * t3, p3]
    return (3, [0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0], [tuple(map(float, q)) for q in P], None)


def offset_blend_g2(p0, t0, k0, p5, t5, k5):
    """Alias' G2 blend between two offset ends (Blend G2): degree 5, tangent lengths c (2 - cos a) / 5 at each end, the
    third CV at twice that along the tangent and off it by 5/4 k a^2 (k the end's curvature vector; Alias 2027.1:
    exact at 13 corner angles, a curved end within 0.0006 mm, alias_check/offset_chain_2027.json)."""
    p0, p5 = np.asarray(p0, dtype=np.float64), np.asarray(p5, dtype=np.float64)
    t0 = np.asarray(t0, dtype=np.float64) / np.linalg.norm(t0)
    t5 = np.asarray(t5, dtype=np.float64) / np.linalg.norm(t5)
    ch = p5 - p0
    c = float(np.linalg.norm(ch))
    e = ch / c
    a0 = c * (2.0 - float(np.dot(t0, e))) / 5.0
    a1 = c * (2.0 - float(np.dot(t5, e))) / 5.0
    P = [p0, p0 + a0 * t0, p0 + 2 * a0 * t0 + 1.25 * np.asarray(k0) * a0 * a0,
         p5 - 2 * a1 * t5 + 1.25 * np.asarray(k5) * a1 * a1, p5 - a1 * t5, p5]
    return (5, [0.0] * 6 + [1.0] * 6, [tuple(map(float, q)) for q in P], None)


def _curvature_vector(c, at_end):
    a, b = _domain(c)
    _p, d1, d2 = [np.array(x) for x in _sc().curve_eval(c, b if at_end else a, 2)[:3]]
    t = d1 / np.linalg.norm(d1)
    return (d2 - np.dot(d2, t) * t) / float(np.dot(d1, d1))


def _unit_tangent(c, at_end):
    a, b = _domain(c)
    d = np.array(_sc().curve_eval(c, b if at_end else a, 1)[1])
    return d / np.linalg.norm(d)


def _restore_joint(A, B, J, blend, tol, CA=None, CB=None, refit=None, g2=False):
    """A offset ending and B offset starting at the joint J of their originals CA, CB: trimmed where they cross
    (inside corner: as Alias 2027.1 the original is cut where its offset meets the other and that piece offset
    again by `refit`), else joined by Alias' G1 blend (Blend on) or both extended until they meet (Blend off).
    Returns (A, B, blend curve or None)."""
    sc = _sc()
    a0, a1 = _domain(A)
    b0, b1 = _domain(B)
    pa = np.array(sc.curve_eval(A, a1, 0)[0])
    pb = np.array(sc.curve_eval(B, b0, 0)[0])
    if np.linalg.norm(pa - pb) <= tol:                # tangent joint: the offsets already meet
        return A, B, None
    tb = _unit_tangent(B, False)
    if float(np.dot(pa - np.asarray(J), tb)) > 0.0:   # inside corner: the offsets overlap
        hit = _meet(A, B, a1, b0, tol)
        if hit is None:
            return A, B, None
        ua, ub = hit
        X = sc.curve_eval(A, ua, 0)[0]
        if refit is not None and CA is not None and CB is not None:
            ca0, ca1 = _domain(CA)
            cb0, cb1 = _domain(CB)
            u = float(sc.curve_closest(CA, tuple(X))[0])
            v = float(sc.curve_closest(CB, tuple(X))[0])
            u, v = _exact_offset_meet(CA, CB, u, v, refit.distance, refit.normal)
            if u <= ca0 + 1e-9 * (ca1 - ca0) or v >= cb1 - 1e-9 * (cb1 - cb0):
                return A, B, None                     # they meet at a far end: nothing would be left of one
            if u < ca1 - 1e-12 * (ca1 - ca0):
                A = refit(sc.curve_split(CA, _norm_param(CA, u))[0])
            if v > cb0 + 1e-12 * (cb1 - cb0):
                B = refit(sc.curve_split(CB, _norm_param(CB, v))[1])
            return A, B, None
        A = sc.curve_split(A, _norm_param(A, ua))[0] if ua < a1 - 1e-12 * (a1 - a0) else A
        B = sc.curve_split(B, _norm_param(B, ub))[1] if ub > b0 + 1e-12 * (b1 - b0) else B
        return A, B, None
    ta = _unit_tangent(A, True)
    if blend and g2:
        return A, B, offset_blend_g2(pa, ta, _curvature_vector(A, True), pb, tb, _curvature_vector(B, False))
    if blend:
        return A, B, offset_blend_g1(pa, ta, pb, tb)
    # Blend off (Alias: both offsets carried on to a sharp corner)
    M = np.stack([ta, -tb], axis=1)
    s = np.linalg.lstsq(M, pb - pa, rcond=None)[0]
    ext = 2.0 * max(float(abs(s[0])), float(abs(s[1])), float(np.linalg.norm(pb - pa)))
    Ae = sc.curve_extend(A, True, ext)
    Be = sc.curve_extend(B, False, ext)
    hit = _meet(Ae, Be, a1, b0, tol)
    if hit is None:
        return A, B, offset_blend_g1(pa, ta, pb, tb)
    ua, ub = hit
    return sc.curve_split(Ae, _norm_param(Ae, ua))[0], sc.curve_split(Be, _norm_param(Be, ub))[1], None


def _keep_joint(A, B, J, C, nrm, tol, max_angle=1.0):
    """Keep Continuity at a tangent joint (Alias 2027.1, alias_check/OFFSET_2027.md): where the originals meet
    tangent (within max_angle degrees) and their offsets A, B meet at one point, the CV before the joint on A and the
    one after it on B move by the same amount along the joint's normal until the three CVs lie on a line (the offsets
    are then tangent). Returns (A, B)."""
    PA = np.asarray(A[2], dtype=np.float64)
    PB = np.asarray(B[2], dtype=np.float64)
    if len(PA) < 3 or len(PB) < 3 or float(np.linalg.norm(PA[-1] - PB[0])) > tol:
        return A, B
    sc = _sc()
    ca, cb = C
    ta = np.asarray(sc.curve_eval(ca, _domain(ca)[1], 1)[1], dtype=np.float64)
    tb = np.asarray(sc.curve_eval(cb, _domain(cb)[0], 1)[1], dtype=np.float64)
    ta, tb = ta / np.linalg.norm(ta), tb / np.linalg.norm(tb)
    if float(np.degrees(np.arccos(np.clip(ta @ tb, -1.0, 1.0)))) > max_angle:
        return A, B
    N = np.asarray(nrm, dtype=np.float64)
    N = N / np.linalg.norm(N)
    t = ta + tb
    nv = np.cross(N, t / np.linalg.norm(t))
    a, b = PA[-1] - PA[-2], PB[1] - PB[0]
    den = float(np.cross(a + b, nv) @ N)
    if abs(den) < 1e-300:
        return A, B
    s = -float(np.cross(a, b) @ N) / den
    PA = PA.copy()
    PB = PB.copy()
    PA[-2] += s * nv
    PB[1] += s * nv
    return ((A[0], A[1], [tuple(map(float, q)) for q in PA], A[3]),
            (B[0], B[1], [tuple(map(float, q)) for q in PB], B[3]))


def offset_chain(curves, d, nrm, tol, restore=True, blend=True, attach=False, mode="AUTOMATIC", degree=3, spans=1,
                 max_spans=False, conn_tol=None, blend_g2=False, keep=False):
    """Curve & COS Offset of several curves as Alias 2027.1: every curve offset by d (to the side n x t along each
    chain), then at the joints of connected curves (Restore Connection) the offsets are trimmed where they cross or,
    where they part, joined by a G1 blend (Blend) or extended to meet; Attach joins each chain's pieces into one curve.
    Returns [(result curve, [input indices], kind)] with kind 'offset', 'blend' or 'attached'."""
    sc = _sc()
    conn_tol = tol if conn_tol is None else conn_tol
    out = []
    for chain, closed in offset_chains(curves, conn_tol):
        Q, J, C = [], [], []

        def refit(c):
            return offset_curve(c, d, nrm, tol, mode, degree, spans, max_spans)[0]
        refit.distance, refit.normal = d, nrm

        for i, r in chain:
            c = _reverse(curves[i]) if r else curves[i]
            C.append(c)
            Q.append(refit(c))
            J.append(np.array(sc.curve_eval(c, _domain(c)[1], 0)[0]))
        blends = [None] * len(Q)
        if restore and len(Q) > 1:
            joints = list(range(len(Q) if closed else len(Q) - 1))
            for k in joints:
                n = (k + 1) % len(Q)
                Q[k], Q[n], blends[k] = _restore_joint(Q[k], Q[n], J[k], blend, max(tol * 1e-3, 1e-12), C[k], C[n],
                                                       refit, blend_g2)
        if keep and len(Q) > 1:                 # Keep Continuity: tangent joints stay tangent
            for k in range(len(Q) if closed else len(Q) - 1):
                n = (k + 1) % len(Q)
                if blends[k] is None:
                    Q[k], Q[n] = _keep_joint(Q[k], Q[n], J[k], (C[k], C[n]), nrm, max(tol * 1e-2, 1e-12))
        if attach and len(Q) > 1:
            pieces = []
            for k in range(len(Q)):
                pieces.append(Q[k])
                if blends[k] is not None:
                    pieces.append(blends[k])
            crv = pieces[0]
            for p_ in pieces[1:]:
                crv = sc.curve_join(crv, p_)[0]
            out.append((_reverse(crv) if chain[0][1] else crv, [i for i, _r in chain], "attached"))
            continue
        for k, (i, r) in enumerate(chain):
            out.append((_reverse(Q[k]) if r else Q[k], [i], "offset"))
            if blends[k] is not None:
                n = chain[(k + 1) % len(chain)][0]
                out.append((blends[k], [i, n], "blend"))
    return out


def curve_offset_deviation(context, ob, samples=200):
    """Show Deviation of Curve Offset: for the offset curve `ob` (history OFFSET_CURVE / OFFSET_CHAIN, not a blend
    piece) the distance of its points from the original, both projected into the offset plane (square to the
    history's normal), against the offset distance; a deviation locator at the largest difference. Returns the
    largest difference as text, or None."""
    import json
    from .diagnose import deviation_locator
    from .surfedit import _mm
    from .surftools import BUILD_KEY
    sc = _sc()
    try:
        spec = json.loads(ob.get(BUILD_KEY, "{}"))
    except (TypeError, ValueError):
        return None
    if spec.get("tool") not in ("OFFSET_CURVE", "OFFSET_CHAIN") or spec.get("kind") == "blend":
        return None
    names = spec.get("curves", [])
    if spec["tool"] == "OFFSET_CHAIN":
        idx = spec.get("idx") or [0]
        names = [names[i] for i in idx if 0 <= i < len(names)]
    srcs = [object_named(n) for n in names]
    if not srcs or any(o is None for o in srcs):
        return None
    n = np.array(spec.get("normal", (0.0, 0.0, 1.0)), dtype=np.float64)
    n /= np.linalg.norm(n) or 1.0

    def flat(c):
        P = np.array(c[2], dtype=np.float64)
        P = P - np.outer(P @ n, n)
        return (c[0], list(c[1]), [tuple(map(float, q)) for q in P], c[3])
    origs = [flat(world(o)) for o in srcs]
    C = world(ob)
    k = C[1]
    ts = np.linspace(float(k[C[0]]), float(k[-C[0] - 1]), samples)
    Q = np.array([sc.curve_eval(C, float(t), 0)[0] for t in ts], dtype=np.float64)
    Qf = Q - np.outer(Q @ n, n)
    d = abs(float(spec.get("distance", 0.0)))
    dev, near = [], []
    for q, qf in zip(Q, Qf):
        best = None
        for O in origs:
            _u, c = sc.curve_closest(O, tuple(map(float, qf)))
            dd = float(np.linalg.norm(np.subtract(c, qf)))
            if best is None or dd < best[0]:
                best = (dd, np.array(c, dtype=np.float64))
        dev.append(abs(best[0] - d))
        # the mark: from the point to where the exact offset would put it (along the in-plane direction)
        v = qf - best[1]
        L = np.linalg.norm(v)
        near.append(q + (v / L * (d - best[0]) if L > 0 else 0.0))
    dev = np.array(dev)
    ext = float(np.linalg.norm(Q.max(0) - Q.min(0)))
    deviation_locator(context, ob.name + "_deviation", Q, np.array(near), dev, {"max": True, "min": False,
                                                                             "comb": True}, ext)
    return f"{ob.name} {_mm(float(dev.max()))}"


class SURFCORE_OT_curve_offset(_Edit, bpy.types.Operator):
    """Curve & COS Offset (Alias): a new curve at a distance in the curve's plane, within the deviation
    tolerance with as few spans as the original allows"""
    bl_idname = "surfcore.curve_offset"
    bl_label = "Curve & COS Offset"
    mode: EnumProperty(name="Offset Mode", items=[
        ("AUTOMATIC", "Automatic", "As few spans as the deviation tolerance allows, starting from the original's "
                                   "spans (Alias default)"),
        ("CV", "CV Offset", "The original's degree and knots, its CVs moved so that the curve keeps the distance "
                            "at each CV's Greville point (the tolerance is not used)"),
        ("EXPLICIT", "Explicit", "The degree and number of spans given below"),
        ("ORIGINAL", "Original", "The original's degree and spans; the tolerance is not used")], default="AUTOMATIC")
    degree_type: EnumProperty(name="Degree Type", items=[
        ("EXPLICIT", "Explicit", "Exactly this degree (Alias default)"),
        ("MIN", "Min", "The original's degree, raised to this one when lower")], default="EXPLICIT")
    degree: IntProperty(name="Degree", default=3, min=1, max=9, description="Explicit mode (Alias default 3)")
    min_degree: IntProperty(name="Min Degree", default=2, min=1, max=9,
                            description="Explicit mode, Degree Min (Alias default 2)")
    spans: IntProperty(name="Spans", default=1, min=1, max=256, description="Explicit mode (Alias default 1)")
    spans_type: EnumProperty(name="Spans Type", items=[
        ("EXPLICIT", "Explicit", "Exactly this many spans, evenly spaced (Alias default)"),
        ("MAX", "Max", "As Automatic (within the tolerance), but at most this many spans")], default="EXPLICIT")
    distance: FloatProperty(name="Offset Distance", default=0.005, unit='LENGTH',
                            description="Alias default 5 mm")
    flip: BoolProperty(name="Flip Offset", default=False)
    measure: EnumProperty(name="Offset Measure", items=[
        ("ARC", "Arc Length", "Curves on surface: the distance measured along the surface (Alias default)"),
        ("CHORD", "Chordal Length", "Curves on surface: the straight distance from the curve")], default="ARC")
    both: BoolProperty(name="Both Sides", default=False)
    plane: EnumProperty(name="Offset Plane", items=[
        ("AUTO", "Auto", "The curve's own plane (the view for a straight or twisted curve)"),
        ("X", "X", "Perpendicular to X"), ("Y", "Y", "Perpendicular to Y"), ("Z", "Z", "Perpendicular to Z"),
        ("VIEW", "View", "Perpendicular to the view direction"),
        ("PICKED", "Picked", "Perpendicular to a construction vector (Picked Vector)")], default="AUTO",
        description="Alias' Offset Plane: the curve is offset within planes perpendicular to this direction")
    picked_vector: StringProperty(name="Picked Vector",
                                  description="Offset Plane Picked: the name of a construction vector (Trim's Retain "
                                              "Vector or Curve Trim's Create Vector make one)")
    tolerance: FloatProperty(name="Deviation Tolerance", default=0.0001, min=1e-9, unit='LENGTH', precision=5,
                             description="Alias default 0.1 mm")
    min_span: FloatProperty(name="Min. Spans Length", default=0.0001, min=0.0, unit='LENGTH', precision=5,
                            description="Automatic (and Explicit Max): spans are not split into pieces shorter than "
                                        "this (Alias default 0.1 mm)")
    attach: BoolProperty(name="Attach", default=False,
                         description="Join the offsets (and blends) of connected curves into one curve")
    restore: BoolProperty(name="Restore Connection", default=True,
                          description="Where picked curves meet, trim their offsets where they cross, or join them "
                                      "(Blend) or extend them to meet where they part (Alias default)")
    blend: BoolProperty(name="Blend", default=True,
                        description="Restore Connection: a G1 blend curve across the gap between offsets that part "
                                    "(Alias default); off: the offsets are extended to a sharp corner")
    blend_continuity: EnumProperty(name="Blend Continuity", items=[
        ("G1", "G1", "A cubic blend, tangent to both offsets (Alias default)"),
        ("G2", "G2", "A degree 5 blend, curvature continuous with both offsets")], default="G1")
    history: BoolProperty(name="Create History", default=True,
                          description="The offset follows when the original curve changes (Alias default)")
    keep_continuity: BoolProperty(name="Keep Continuity", default=False,
                                  description="Picked curves meeting tangent: their offsets are made tangent at the "
                                              "joint (Alias: off)")
    keep_level: EnumProperty(name="Keep", items=[
        ("G1", "G1", "Tangent (Alias default)"),
        ("G2", "G2", "Alias 2027.1 gave the G1 result on its test (G1 originals); built as G1")], default="G1")
    cut_loops: BoolProperty(name="Cut Curve Loops", default=False,
                            description="An offset larger than the curve's radius turns back in a loop: cut the "
                                        "pieces where they cross and leave the loop out (Alias: off; the offset is "
                                        "split at its cusps either way)")
    show_deviation: BoolProperty(name="Show Deviation", default=False,
                                 description="After building, a deviation locator on each offset curve: how far its "
                                             "distance from the original (within the offset plane) differs from the "
                                             "offset distance (Alias' pref mo_curve_offset_show_deviation: off)")
    chain_select: chain_select_prop()
    sc_view: VIEW_PROP

    def execute(self, context):
        before = set(bpy.data.objects.keys())
        with min_span_length(self.min_span):
            r = self._execute(context)
        if 'FINISHED' in r and self.show_deviation:
            out = [txt for ob in bpy.data.objects if ob.name not in before
                   for txt in [curve_offset_deviation(context, ob)] if txt]
            if out:
                self.report({'INFO'}, "Show Deviation: largest " + ", ".join(out))
            else:
                self.report({'INFO'}, "Show Deviation: needs Create History (and not on curves on surface)")
        return r

    def _execute(self, context):
        import json
        from .surftools import BUILD_KEY
        cs = self.curves(context)
        if not cs:
            return {'CANCELLED'}
        if self.plane == "PICKED":
            try:
                picked_vector_axis(self.picked_vector)
            except ValueError as e:
                self.report({'WARNING'}, f"Curve & COS Offset: {e}")
                return {'CANCELLED'}
        made, info = [], []
        d0 = -self.distance if self.flip else self.distance
        turned = set()
        if self.chain_select:
            # Chain Select: the run offset as connected curves (offset_chain turns them to run on, so all go to one side
            # and the pieces meet); curves on surface of a run drawn the other way get the other side
            runs = chain_runs(context, cs)
            cs = [o for run, _closed in runs for o in sorted((x for x, _r in run), key=lambda x: x not in cs)]
            turned = {o.name for run, _closed in runs for o, r in run if r}
        plain = [o for o in cs if _cos_surface(o) is None]
        together = len(plain) > 1 and (self.restore or self.attach or self.chain_select)
        if together:
            made += self._offset_connected(context, plain, d0)
        for o in cs:
            if _cos_surface(o) is not None:           # a curve on surface: offset along the surface
                made += self._offset_cos(context, o, -d0 if o.name in turned else d0)
                continue
            if together:
                continue
            c = world(o)
            nrm = self._normal(c, context)
            for d in ([d0, -d0] if self.both else [d0]):
                try:
                    res = offset_curve_pieces(c, d, nrm, self.tolerance, self.mode, self._deg(), self.spans,
                                              self.spans_type == "MAX", self.cut_loops, self.restore, self.blend,
                                              self.blend_continuity == "G2")
                    for k, (r, note) in enumerate(res):
                        if note:
                            info.append(note.replace("{mm}", f"{note_mm(note, self._mm(context))}"))
                        ob = new_curve(context, "offset", r, o)
                        if self.history:
                            ob[BUILD_KEY] = json.dumps({"tool": "OFFSET_CURVE", "rule": "ALIAS2027B", "curves": [o.name], "surfaces": [],
                                                        "distance": d, "normal": list(nrm), "tol": self.tolerance,
                                                        "mode": self.mode, "degree": self._deg(),
                                                        "spans": self.spans, "spans_type": self.spans_type,
                                                        "cut_loops": self.cut_loops, "piece": k, "min_span": self.min_span,
                                                        "restore": self.restore, "blend": self.blend,
                                                        "g2": self.blend_continuity == "G2",
                                                        "plane": self.plane, "vector": self.picked_vector})
                        made.append(ob)
                except (ValueError, np.linalg.LinAlgError) as e:
                    self.report({'WARNING'}, f"{o.name}: {e}")
        _select(context, made)
        if info:
            self.report({'INFO'}, "Offset: " + "; ".join(i.split("|")[0] for i in info))
        return {'FINISHED'} if made else {'CANCELLED'}

    def draw(self, context):
        """As Alias' option window: Degree / Spans only in Explicit mode, the tolerance only in Automatic."""
        lay = self.layout
        lay.use_property_split = True
        lay.prop(self, "mode")
        lay.prop(self, "distance")
        lay.prop(self, "flip")
        row = lay.row()
        row.active = any(_cos_surface(o) is not None for o in context.selected_objects)
        row.prop(self, "measure")
        if self.mode == "EXPLICIT":
            lay.row().prop(self, "degree_type", expand=True)
            lay.prop(self, "degree" if self.degree_type == "EXPLICIT" else "min_degree")
            lay.row().prop(self, "spans_type", expand=True)
            lay.prop(self, "spans")
        col = lay.column()
        col.active = self.mode in ("AUTOMATIC", "CV") or (self.mode == "EXPLICIT" and self.spans_type == "MAX")
        col.prop(self, "tolerance")
        col.prop(self, "min_span")
        lay.prop(self, "both")
        lay.prop(self, "plane")
        if self.plane == "PICKED":
            lay.prop_search(self, "picked_vector", context.scene, "objects")
        lay.prop(self, "attach")
        lay.prop(self, "restore")
        lay.prop(self, "cut_loops")
        lay.prop(self, "keep_continuity")
        row = lay.row()
        row.active = self.keep_continuity
        row.prop(self, "keep_level", expand=True)
        col = lay.column()
        col.active = self.restore
        col.prop(self, "blend")
        row = col.row()
        row.active = self.restore and self.blend
        row.prop(self, "blend_continuity", expand=True)
        lay.prop(self, "history")
        lay.prop(self, "show_deviation")

    def _deg(self):
        """The degree passed on: Explicit as given, Min as a negative number (offset_curve)."""
        return self.degree if self.degree_type == "EXPLICIT" else -self.min_degree

    @staticmethod
    def _mm(context):
        from .units import mm_per_unit
        return mm_per_unit(context.scene)

    def _normal(self, crv, context):
        """The offset plane's normal: Auto (the curve's plane), a world axis, or the view direction."""
        if self.plane in ("X", "Y", "Z"):
            return {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}[self.plane]
        if self.plane == "VIEW":
            return tuple(map(float, view_axis(self, context)))
        if self.plane == "PICKED":
            return picked_vector_axis(self.picked_vector)
        return _plane_normal(crv, context, self)

    def _offset_connected(self, context, objs, d0):
        """Several picked curves: offset together, the connections restored at their joints (Alias' Restore
        Connection / Blend / Attach). Curves that meet nothing come out as single offsets. With Create History each
        piece follows its originals (the whole chain is offset again)."""
        crvs = [world(o) for o in objs]
        allp = [p for c in crvs for p in c[2]]
        nrm = self._normal((3, [], allp, None), context)
        made = []
        for d in ([d0, -d0] if self.both else [d0]):
            try:
                res = offset_chain(crvs, d, nrm, self.tolerance, self.restore, self.blend, self.attach, self.mode,
                                   self._deg(), self.spans, self.spans_type == "MAX",
                                   blend_g2=self.blend_continuity == "G2", keep=self.keep_continuity)
            except (ValueError, np.linalg.LinAlgError) as e:
                self.report({'WARNING'}, f"Offset: {e}")
                continue
            for crv, idx, kind in res:
                ob = new_curve(context, "offset" if kind != "blend" else "offset blend", crv, objs[idx[0]])
                if self.history:
                    import json
                    from .surftools import BUILD_KEY
                    ob[BUILD_KEY] = json.dumps({
                        "tool": "OFFSET_CHAIN", "rule": "ALIAS2027B", "curves": [o.name for o in objs], "surfaces": [], "distance": d,
                        "normal": list(nrm), "tol": self.tolerance, "mode": self.mode, "degree": self._deg(),
                        "spans": self.spans, "spans_type": self.spans_type, "restore": self.restore,
                        "blend": self.blend, "attach": self.attach, "g2": self.blend_continuity == "G2",
                        "keep": self.keep_continuity, "kind": kind, "idx": list(idx), "min_span": self.min_span,
                        "plane": self.plane, "vector": self.picked_vector})
                made.append(ob)
        return made

    def _offset_cos(self, context, o, d0):
        """COS offset: new curves on the same surface at the offset distance from the curve, on the side n x t
        (Flip: the other side, Both Sides: both). Offset Measure Arc Length (Alias default): the distance along the
        surface, walking straight across the curve (Alias 2027.1: 5 mm across a strongly curved surface, where the
        chord is 4.986); Chordal Length: the straight distance (as Tubular Offset's lines), cut at the edges."""
        from .surfedit import sworld
        from .tuboffset import frames_on_surface, geodesic_offset_lines, make_offset_cos, offset_lines, one_mm
        sc = _sc()
        surf = _cos_surface(o)
        S = sworld(surf)
        try:
            fr = frames_on_surface(sc, S, world(o), 0.0)
            if self.measure == "ARC":
                lines = geodesic_offset_lines(sc, S, fr, abs(d0))
            else:
                lines = offset_lines(sc, S, fr, abs(d0), 0.0, 0.0, one_mm({"mm": True}))
        except (ValueError, np.linalg.LinAlgError) as e:
            self.report({'WARNING'}, f"{o.name}: {e}")
            return []
        made = []
        for side in ([1.0, -1.0] if self.both else [1.0 if d0 >= 0 else -1.0]):
            if side not in lines:
                self.report({'INFO'}, f"{o.name}: the offset on that side leaves the surface")
                continue
            uv, pts = lines[side]
            ob = make_offset_cos(context, "offset", sc, uv, pts, surf)
            if self.history:                      # follows the curve and the surface (Tubular Offset's lines)
                import json
                from .surftools import BUILD_KEY
                tol = max(float(getattr(context.scene, "surfcore_tol_position", 1e-5)), 1e-9)
                ob[BUILD_KEY] = json.dumps({"tool": "TUBOFFCOS", "curves": [o.name], "surfaces": [surf.name],
                                            "radius": abs(d0), "side": side, "ext": 0.0, "tol": tol,
                                            "toff": 0.0, "noff": 0.0, "measure": self.measure, "mm": True})
            made.append(ob)
        return made


def _cos_surface(o):
    """The surface object a curve on surface lies on, or None."""
    import json
    from .surfedit import COS_KEY
    if COS_KEY not in o:
        return None
    try:
        return object_named(json.loads(o[COS_KEY]).get("surface", ""))
    except (ValueError, AttributeError):
        return None


PRINCIPAL = {"XY": (2, 0), "YZ": (0, 1), "XZ": (1, 0)}     # plane -> (normal axis, first in-plane axis)


def planarize_plane(P, kind, lock_ends, view=None, cplane_frame=None, principal="XY"):
    """(origin, normal) of the plane Curve Planarize projects onto, as Alias 2027.1 (alias_check/PLANARIZE_2027.md).

    Best: the CVs' least-squares plane; with Lock Ends the plane through the two end CVs and the CVs' middle. Axis: the principal plane
    through that middle. View: the plane through both ends that is seen edge on. User Defined Plane: the construction plane itself
    (cplane_frame: its normal and a point of it); Lock Ends does nothing there, as in Axis and View."""
    P = np.asarray(P, dtype=np.float64)
    c, d = P.mean(axis=0), P[-1] - P[0]
    size = float(np.ptp(P, axis=0).max()) or 1.0

    def across(v):
        """The normal of the plane through the ends that also holds v (None: v runs along them)."""
        n = np.cross(d, v)
        s = float(np.linalg.norm(n))
        return n / s if s > 1e-9 * size * max(float(np.linalg.norm(v)), 1e-300) else None
    if kind == "AXIS":
        return c, np.eye(3)[PRINCIPAL[principal][0]]
    if kind == "VIEW" and view is not None:
        n = across(np.asarray(view[0], dtype=np.float64))
        if n is not None:
            return P[0], n
    if kind == "USER" and cplane_frame is not None:
        n0 = np.asarray(cplane_frame[0], dtype=np.float64)
        return np.asarray(cplane_frame[1], dtype=np.float64), n0 / np.linalg.norm(n0)
    if lock_ends:
        n = across(c - P[0])
        if n is not None:
            return P[0], n
    return c, np.linalg.svd(P - c)[2][2]


class SURFCORE_OT_curve_planarize(_Edit, bpy.types.Operator):
    """Curve Planarize (Alias): project the CVs onto a plane; Lock Ends keeps the end CVs where they are"""
    bl_idname = "surfcore.curve_planarize"
    bl_label = "Curve Planarize"
    plane: EnumProperty(name="Default Projection Plane", items=[
        ("BEST", "Best", "The plane the curve is closest to"),
        ("AXIS", "Axis", "A principal plane (XY, YZ, XZ)"),
        ("USER", "User Defined Plane", "The construction plane picked with the curves, else the one that is set"),
        ("VIEW", "View", "The plane through both ends that is seen edge on: the curve becomes a line in this view")], default="BEST")
    lock_ends: BoolProperty(name="Lock Ends", default=True,
                            description="Best: the end CVs stay; the plane goes through them")
    principal: EnumProperty(name="Principal Plane", items=[("XY", "XY", ""), ("YZ", "YZ", ""), ("XZ", "XZ", "")],
                            default="XY")
    keep_originals: BoolProperty(name="Keep Originals", default=True,
                                 description="Keep the old curve; the result is a new curve (Alias default)")
    sc_view: VIEW_PROP
    sc_view_x: bpy.props.FloatVectorProperty(size=3, default=(0.0, 0.0, 0.0), options={'HIDDEN', 'SKIP_SAVE'})

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "plane")
        r = lay.row()
        r.enabled = self.plane == "BEST"            # greyed in Alias
        r.prop(self, "lock_ends")
        if self.plane == "AXIS":
            lay.prop(self, "principal")
        lay.prop(self, "keep_originals")

    def execute(self, context):
        cs = self.curves(context)
        if not cs:
            return {'CANCELLED'}
        vz = view_axis(self, context)
        if not any(tuple(self.sc_view_x)):
            rv3d = getattr(context, "region_data", None)
            self.sc_view_x = tuple(map(float, rv3d.view_rotation.to_matrix().col[0])) if rv3d is not None \
                else (1.0, 0.0, 0.0)
        frame = None
        if self.plane == "USER":
            from .evaluate import CPLANE_KEY
            m = context.scene.get(CPLANE_KEY)
            own = next((o for o in context.selected_objects if o.get("sc_construction") == "PLANE"), None)
            if own is not None:                                 # one picked with the curves (Alias asks for it)
                m = [x for row in own.matrix_world.normalized() for x in row]
            if not m:
                self.report({'INFO'}, "Curve Planarize: pick a construction plane with the curves or set one; using Best")
            else:
                Mx = np.array(list(m)).reshape(4, 4)
                frame = (Mx[:3, 2], Mx[:3, 3])
        made = []
        for o in cs:
            d, k, P, w = world(o)
            o_, n = planarize_plane(P, self.plane if frame is not None or self.plane != "USER" else "BEST",
                                    self.lock_ends, (vz, tuple(self.sc_view_x)), frame, self.principal)
            Q = np.asarray(P, dtype=np.float64)
            Q = Q - np.outer((Q - o_) @ n, n)
            crv = (d, k, [tuple(map(float, q)) for q in Q], w)
            if self.keep_originals:
                made.append(new_curve(context, "planarize", crv, o))
            else:
                replace_curve(o, crv)
                made.append(o)
        _select(context, made)
        return {'FINISHED'}


class SURFCORE_OT_curve_smooth(_Edit, bpy.types.Operator):
    """Smooth: even out the interior CVs as Alias does (the end CVs stay; a closed curve stays as it is)"""
    bl_idname = "surfcore.curve_smooth"
    bl_label = "Smooth Curve"
    factor: FloatProperty(name="Smoothing Factor", default=0.2, min=0.0, max=1.0,
                          description="How strongly one press smooths; smaller moves less (Alias' pref "
                                      "mo_vsrsmooth_smoothing_factor 0.2, shared with surfaces)")
    iterations: IntProperty(name="Iterations", default=1, min=1, max=100,
                            description="Presses of Alias' Smooth button: each one smooths the last result again")
    undo: FloatProperty(name="Undo", default=1.0, min=0.0, max=1.0,
                        description="Blend between the result (1) and the original (0) (Alias' pref "
                                    "mo_vsrsmooth_partial_undo 1)")
    check_deviation: BoolProperty(name="Check Deviation", default=True,
                                  description="Report the largest deviation between the original and the result "
                                              "(Alias' pref mo_vsrsmooth_deviation: on)")
    proxy_display: BoolProperty(name="Proxy Display", default=True,
                                description="The original hull drawn in green (Alias' pref mo_vsrsmooth_proxy_display: "
                                            "on)")
    keep_originals: BoolProperty(name="Keep Originals", default=False,
                                 description="The smoothed curve is a new one; the original stays (Alias' pref "
                                             "mo_vsrsmooth_keep_originals: off)")

    def execute(self, context):
        from .hullsmooth import smooth_rows
        from .surfedit import _mm, set_proxy
        cs = self.curves(context)
        if not cs:
            return {'CANCELLED'}
        olds, devs, made = [], [], []
        for o in cs:
            d, k, p, w = world(o)
            P0 = np.asarray(p, dtype=np.float64)
            P1 = P0
            for _ in range(self.iterations):
                P1 = smooth_rows(d, k, P1, self.factor, w)
            P1 = P0 + (P1 - P0) * self.undo     # Alias' Undo slider
            new = (d, k, [tuple(map(float, q)) for q in P1], w)
            olds.append(P0[:, None, :])
            if self.check_deviation:
                ts = np.linspace(k[d], k[-d - 1], 201)
                A = np.array([_sc().curve_eval((d, k, p, w), float(t), 0)[0] for t in ts])
                B = np.array([_sc().curve_eval(new, float(t), 0)[0] for t in ts])
                devs.append(float(np.linalg.norm(A - B, axis=1).max()))
            if self.keep_originals:
                made.append(new_curve(context, o.name + "_smooth", new, like=o))
            else:
                replace_curve(o, new)
            if devs:
                (made[-1] if self.keep_originals else o)["sc_report"] = f"Smooth: maximum deviation is {_mm(devs[-1])}"
        set_proxy(olds if self.proxy_display else [])
        if made:
            _select(context, made)
        if devs:
            self.report({'INFO'}, f"Smooth: maximum deviation is {_mm(max(devs))}")
        return {'FINISHED'}


def alias_pieces(orig, a, b):
    """The two pieces of a split (normalised to 0..1 by the core) parameterised as Alias' Detach
    (alias_check/DETACH_2027.md): the original's range scaled to its span count, each piece starting at 0; the pieces of a
    one-span curve each have the range 1 (detach_keep_2027.json)."""
    deg = orig[0]
    spans = len(set(float(x) for x in orig[1][deg:len(orig[1]) - deg])) - 1

    def scaled(c):
        k = [float(x) * (spans if spans > 1 else 1.0 / (c[1][-1] - c[1][0])) for x in c[1]]
        return c[0], [x - k[0] for x in k], c[2], c[3]
    return scaled(a), scaled(b)


class SURFCORE_OT_curve_break(_Edit, bpy.types.Operator):
    """Break / Detach: split a curve in two at a parameter (or where another picked curve crosses it)"""
    bl_idname = "surfcore.curve_break"
    bl_label = "Break Curve"
    at: FloatProperty(name="At (0..1)", default=0.5, min=0.001, max=0.999)
    at_crossing: BoolProperty(name="At the second curve", default=True,
                              description="With two curves picked: break the first where it comes closest to the second")
    keep_originals: BoolProperty(name="Keep Originals", default=False,
                                 description="The original stays and both pieces are new curves (Alias: off)")

    def execute(self, context):
        cs = self.curves(context)
        if not cs:
            return {'CANCELLED'}
        o = cs[0]
        c = world(o)
        t = self.at
        if self.at_crossing and len(cs) > 1:
            t = closest_between(c, world(cs[1]))[0]
            t = min(max(t, 0.001), 0.999)
        if _is_periodic(c):                            # Alias: a closed curve opens there into one curve
            k0, k1 = float(c[1][c[0]]), float(c[1][-c[0] - 1])
            opened = detach_periodic(c, k0 + t * (k1 - k0))
            if self.keep_originals:
                o = new_curve(context, o.name + " part", opened, o)
            else:
                replace_curve(o, opened)
            _select(context, [o])
            return {'FINISHED'}
        try:
            a, b = alias_pieces(c, *_sc().curve_split(c, t))
        except ValueError as e:
            self.report({'WARNING'}, str(e))
            return {'CANCELLED'}
        like = o
        if self.keep_originals:
            o = new_curve(context, like.name + " part", a, like)
        else:
            replace_curve(o, a)
        nb = new_curve(context, like.name + " part", b, like)
        _select(context, [o, nb])
        return {'FINISHED'}


def inflections(c, tol_deg=1e-9):
    """Normalized parameters (0..1) where a curve's bending changes side within its best-fit plane."""
    sc = _sc()
    deg, knots = c[0], c[1]
    a, b = knots[deg], knots[-deg - 1]
    pts = np.array(c[2], dtype=float)
    centred = pts - pts.mean(axis=0)
    if len(pts) < 3 or np.linalg.matrix_rank(centred, tol=1e-9 * (np.abs(centred).max() + 1e-300)) < 2:
        return []
    n = np.linalg.svd(centred)[2][2]                 # plane normal
    spans = max(len(set(knots)) - 1, 1)
    m = 64 * spans + 1

    def side(t):
        d = sc.curve_eval(c, a + (b - a) * t, 2)
        return float(np.dot(np.cross(d[1], d[2]), n))

    ts = np.linspace(0.0, 1.0, m)
    vals = [side(t) for t in ts]
    scale = max(abs(v) for v in vals) or 1.0
    out = []
    last = None                                  # index of the last sample with a clear side
    for k in range(m):
        if abs(vals[k]) < 1e-9 * scale:
            continue
        if last is not None and vals[last] * vals[k] < 0:
            lo, hi, v0 = ts[last], ts[k], vals[last]
            for _ in range(60):
                mid = 0.5 * (lo + hi)
                sm = side(mid)
                if abs(sm) < 1e-12 * scale:
                    lo = hi = mid
                    break
                if sm * v0 > 0:
                    lo = mid
                else:
                    hi = mid
            t = 0.5 * (lo + hi)
            if 1e-6 < t < 1 - 1e-6:
                out.append(t)
        last = k
    return out


class SURFCORE_OT_break_inflections(_Edit, bpy.types.Operator):
    """Break Curve at Inflections: split each picked curve where its bending changes side (as Alias: the
    pieces replace the curve)"""
    bl_idname = "surfcore.break_inflections"
    bl_label = "Break Curve at Inflections"

    def execute(self, context):
        cs = self.curves(context)
        if not cs:
            return {'CANCELLED'}
        made, broken, pieces_n = [], 0, 0
        for o in cs:
            c = world(o)
            ts = inflections(c)
            if not ts:
                made.append(o)
                continue
            pieces_n += len(ts) + 1
            pieces, rest, done = [], c, 0.0
            for t in ts:                         # split the remainder; map t into its own 0..1
                u = (t - done) / (1.0 - done)
                a, rest = _sc().curve_split(rest, u)
                pieces.append(a)
                done = t
            pieces.append(rest)
            replace_curve(o, pieces[0])
            made.append(o)
            for k, pc in enumerate(pieces[1:], 1):
                made.append(new_curve(context, f"{o.name} part{k}", pc, o))
            broken += 1
        _select(context, made)
        self.report({'INFO'}, f"Break at Inflections: {broken} curve(s) broken into {pieces_n} piece(s)"
                    if broken else "Break at Inflections: no inflections found")
        return {'FINISHED'}


def closest_between(a, b, n=200):
    """(normalized t on a, normalized t on b, distance) where curves a and b come closest."""
    sc = _sc()
    pa = np.array(sc.curve_polyline(a, 40))
    best = (0.0, 0.0, 1e300)
    for p in pa[:: max(1, len(pa) // n)]:
        u, q = sc.curve_closest(b, tuple(p))
        d = float(np.linalg.norm(np.array(q) - p))
        if d < best[2]:
            best = (tuple(p), u, d)
    p, ub, _ = best
    ua, q = sc.curve_closest(a, p)
    for _ in range(20):                          # alternate projections
        ub, qb = sc.curve_closest(b, tuple(q))
        ua, q = sc.curve_closest(a, tuple(qb))
    d = float(np.linalg.norm(np.array(q) - np.array(sc.curve_eval(b, ub, 0)[0])))
    return _norm_param(a, ua), _norm_param(b, ub), d


class SURFCORE_OT_curve_join(_Edit, bpy.types.Operator):
    """Join / Attach: two curves into one (the closest ends meet, the gap is closed)"""
    bl_idname = "surfcore.curve_join"
    bl_label = "Join Curves"
    need = 2
    keep: BoolProperty(name="Keep originals", default=False)

    def execute(self, context):
        cs = self.curves(context)
        if not cs:
            return {'CANCELLED'}
        crv = world(cs[0])
        gaps = []
        for o in cs[1:]:
            try:
                crv, g = _sc().curve_join(crv, world(o))
            except ValueError as e:
                self.report({'WARNING'}, str(e))
                return {'CANCELLED'}
            gaps.append(g)
        ob = new_curve(context, cs[0].name + " joined", crv, cs[0])
        if not self.keep:
            from .curves import _display_child
            for o in cs:
                d = _display_child(o)
                if d:
                    bpy.data.objects.remove(d)
                bpy.data.objects.remove(o)
        _select(context, [ob])
        self.report({'INFO'}, f"Joined, largest gap closed {max(gaps):.3g}")
        return {'FINISHED'}


def _clicked_at(ob):
    """The world point where the curve was clicked while the tool waited for it, or None."""
    from .surftools import _pick_where
    w = _pick_where.get(ob.name)
    return None if w is None else np.array(w, dtype=np.float64)


def keypoint_params(ob, c):
    """Interior parameters of a curve's keypoints (Alias' Keypoint Curve Toolbox > Break): the points a keypoint
    curve was drawn with that lie on it, else its edit points (interior knots)."""
    from .keypoints import KEYPOINT_KINDS, placed_input
    from .curves import INPUT_KEY, curve_def
    sc = _sc()
    deg, knots = c[0], c[1]
    k0, k1 = float(knots[deg]), float(knots[-deg - 1])
    eps = 1e-9 * max(k1 - k0, 1.0)
    out = []
    if INPUT_KEY in ob and curve_def(ob).get("kind") in KEYPOINT_KINDS:
        flat = placed_input(ob)
        size = float(np.ptp(np.array(c[2], dtype=np.float64), axis=0).max()) or 1.0
        for k in range(0, len(flat) - 2, 3):
            u, q = sc.curve_closest(c, tuple(flat[k:k + 3]))
            if np.linalg.norm(np.array(q) - np.array(flat[k:k + 3])) < 1e-7 * size and k0 + eps < u < k1 - eps:
                out.append(float(u))
    if not out:
        out = [float(x) for x in sorted(set(float(x) for x in knots[deg + 1:len(knots) - deg - 1])) if k0 + eps < x < k1 - eps]
    return sorted(set(out))


class SURFCORE_OT_curve_break_keypoint(_Edit, bpy.types.Operator):
    """Break Curve at Keypoint (Alias' Keypoint Curve Toolbox): click a curve at a keypoint (or an edit point of a
    regular curve): the curve is split there in two"""
    bl_idname = "surfcore.curve_break_keypoint"
    bl_label = "Break Curve at Keypoint"

    def execute(self, context):
        cs = self.curves(context)
        if not cs:
            return {'CANCELLED'}
        o = cs[0]
        c = world(o)
        deg, knots = c[0], c[1]
        k0, k1 = float(knots[deg]), float(knots[-deg - 1])
        us = keypoint_params(o, c)
        if _is_periodic(c):
            us = us or [float(x) for x in sorted(set(float(x) for x in knots[deg:len(knots) - deg]))[:-1]]
        if not us:
            self.report({'WARNING'}, f"{o.name} has no keypoint to break at")
            return {'CANCELLED'}
        at = _clicked_at(o)
        sc = _sc()
        if at is None:                                   # picked before the tool: the keypoint nearest the middle
            u = min(us, key=lambda x: abs(x - 0.5 * (k0 + k1)))
        else:
            u = min(us, key=lambda x: float(np.linalg.norm(np.array(sc.curve_eval(c, x, 0)[0]) - at)))
        if _is_periodic(c):
            replace_curve(o, detach_periodic(c, u))
            _select(context, [o])
            return {'FINISHED'}
        try:
            a, b = alias_pieces(c, *sc.curve_split(c, (u - k0) / (k1 - k0)))
        except ValueError as e:
            self.report({'WARNING'}, str(e))
            return {'CANCELLED'}
        replace_curve(o, a)
        from .surfedit import _alias_copy_name
        nb = new_curve(context, _alias_copy_name(o.name), b, o)     # Alias 2027.1: the second piece is name#2
        _select(context, [o, nb])
        return {'FINISHED'}


def keypoint_join(c, p, joint):
    """Alias 2027.1's Join Curves (alias_check/KEYPOINT_JOIN_2027.md, read over its MCP): the picked curve `c` and
    the curve `p` ending at the same point `joint` become one curve that starts at c's free end; degree at least 3
    (degree-1 pieces are raised exactly), each piece keeps its parameter range (p's follows c's), a full knot
    (C0) at the joint."""
    sc = _sc()
    J = np.asarray(joint, dtype=np.float64)
    dist = lambda q: float(np.linalg.norm(np.asarray(q, dtype=np.float64) - J))
    if dist(c[2][0]) < dist(c[2][-1]):
        c = _reverse_curve(c)
    if dist(p[2][-1]) < dist(p[2][0]):
        p = _reverse_curve(p)
    D = max(3, int(c[0]), int(p[0]))
    if c[0] < D:
        c = sc.curve_change_degree(c, D)[0]
    if p[0] < D:
        p = sc.curve_change_degree(p, D)[0]
    if (c[3] is None) != (p[3] is None) or (c[3] is not None and abs(float(c[3][-1]) - float(p[3][0])) > 1e-12):
        return sc.curve_join(c, p)[0]                    # rational pieces with different joint weights
    kc = [float(x) for x in c[1]]
    kp = [float(x) for x in p[1]]
    shift = kc[-1] - kp[0]
    knots = kc[:-1] + [x + shift for x in kp[D + 1:]]
    jp = (np.asarray(c[2][-1], dtype=np.float64) + np.asarray(p[2][0], dtype=np.float64)) / 2
    pts = [tuple(map(float, q)) for q in c[2][:-1]] + [tuple(jp)] + [tuple(map(float, q)) for q in p[2][1:]]
    w = None if c[3] is None else [float(x) for x in c[3]] + [float(x) for x in p[3][1:]]
    return D, knots, pts, w


class SURFCORE_OT_curve_join_keypoint(_Edit, bpy.types.Operator):
    """Join Curves (Alias' Keypoint Curve Toolbox): click the keypoint or edit point where two curves end at the
    same place: they become one curve"""
    bl_idname = "surfcore.curve_join_keypoint"
    bl_label = "Join Curves"
    tolerance: FloatProperty(name="Tolerance", default=0.0001, min=0.0, unit='LENGTH',
                             description="How close the two ends must be (Alias: coincident)")

    def execute(self, context):
        from .curves import is_sc_curve
        cs = self.curves(context)
        if not cs:
            return {'CANCELLED'}
        o = cs[0]
        c = world(o)
        ends = [np.array(c[2][0], dtype=np.float64), np.array(c[2][-1], dtype=np.float64)]
        at = _clicked_at(o)
        order = [0, 1] if at is None else sorted((0, 1), key=lambda i: float(np.linalg.norm(ends[i] - at)))
        tol = max(self.tolerance, 1e-9)
        others = cs[1:] or [ob for ob in context.visible_objects
                            if ob is not o and is_sc_curve(ob) and not ob.get("sc_display")]
        partner = joint = None
        for i in order:
            for ob in others:
                oc = world(ob)
                near = min(tol, max(0.25 * min(_length(c), _length(oc)), 1e-9))      # (a curve shorter than the tolerance: not its other end)
                if min(np.linalg.norm(np.array(oc[2][0]) - ends[i]), np.linalg.norm(np.array(oc[2][-1]) - ends[i])) <= near:
                    partner, joint = ob, ends[i]          # (the end where the other curve is, not always the clicked one)
                    break
            if partner is not None:
                break
        if partner is None:
            self.report({'WARNING'}, "Join Curves: no other curve ends at that point")
            return {'CANCELLED'}
        try:
            crv = keypoint_join(c, world(partner), joint)
        except ValueError as e:
            self.report({'WARNING'}, str(e))
            return {'CANCELLED'}
        name = o.name
        ob = new_curve(context, name + " joined", crv, o)
        from .curves import _display_child
        for x in (o, partner):
            d = _display_child(x)
            if d:
                bpy.data.objects.remove(d)
            bpy.data.objects.remove(x)
        ob.name = name                                   # Alias: the result keeps the picked curve's name
        _select(context, [ob])
        return {'FINISHED'}


def _reverse_curve(crv):
    deg, k, P, w = crv
    k = [float(x) for x in k]
    return deg, [k[0] + k[-1] - x for x in reversed(k)], list(reversed(P)), None if w is None else list(reversed(w))


def raise_degree(crv, q):
    """The same curve at the higher degree q, as Alias' Attach raises it (alias_check/ATTACH_2027.md): cut into its Bezier
    pieces, each raised exactly (weights carried along), so every inner knot becomes full."""
    p, k, P, w = crv
    if q <= p:
        return p, [float(x) for x in k], [tuple(map(float, x)) for x in P], w
    c = (p, [float(x) for x in k], P, w)
    for x in sorted({x for x in c[1][p + 1:-p - 1]}):
        for _ in range(p - sum(1 for y in c[1] if abs(y - x) < 1e-12)):
            c = insert_knot(c, x)
    W = np.ones(len(c[2])) if w is None else np.asarray(c[3], dtype=np.float64)
    H = np.hstack([np.asarray(c[2], dtype=np.float64) * W[:, None], W[:, None]])
    br = [c[1][0]] + sorted({x for x in c[1][p + 1:-p - 1]}) + [c[1][-1]]
    out = []
    for i in range(len(br) - 1):
        B = H[i * p:(i + 1) * p + 1]
        for n in range(p, q):
            j = np.arange(n + 2)[:, None] / (n + 1.0)
            B = j * np.vstack([B[:1], B]) + (1 - j) * np.vstack([B, B[-1:]])
        out.append(B if i == 0 else B[1:])
    H = np.vstack(out)
    knots = [br[0]] * (q + 1) + [x for x in br[1:-1] for _ in range(q)] + [br[-1]] * (q + 1)
    return (q, knots, [tuple(map(float, x)) for x in H[:, :3] / H[:, 3:]], None if w is None else [float(x) for x in H[:, 3]])


def length_fraction(crv, at):
    """Where a point (the place of a pick) lies along a curve: 0 at its start, 1 at its end, by length."""
    a, b = _domain(crv)
    t = _sc().curve_closest(crv, tuple(map(float, at)))[0]
    s = np.array([_sc().curve_eval(crv, float(x), 0)[0] for x in np.linspace(a, b, 201)])
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(s, axis=0), axis=1))])
    return float(np.interp(t, np.linspace(a, b, 201), s)) / s[-1] if s[-1] > 0 else 0.5


def attach_ends(cs, crvs):
    """For two picked curves which ends Attach joins, as Alias: those nearer to where the curves were picked:
    (first at its end?, second at its end?), or None when a pick is not known (the closest ends then)."""
    from .surftools import _pick_where
    out = []
    for o, c in zip(cs, crvs):
        w = _pick_where.get(o.name)
        if w is None:
            return None
        out.append(length_fraction(c, w) >= 0.5)
    return tuple(out)


def attach_curves(a, b, mode="BLEND", position=0.1, bias=0.5, insert_spans=False, orient=True, ends=None, per_span=False):
    """Alias' Object Edit > Attach for two curves (alias_check/ATTACH_2027.md). The closest pair of ends is joined
    (the curves are turned around as needed); the result runs along the first curve.
    BLEND (Alias' default): with Insert Spans, a knot is first put into the end span of each curve at Position (a
    fraction of that span); then the last two CVs of the first curve and the first two of the second are replaced by
    one CV between the two end CVs (Blend Bias 1: at the first curve's end, 0: at the second's), with one simple
    knot at the joint: the curve is C2 there and its shape changes near the joint.
    CONNECT: each curve's parameter range is scaled to its span count, and a straight span (as long in the parameter
    as the mean of the two end spans) joins the ends, with full knots: the shape is kept.
    Alias 2027.1 besides: the lower of two degrees is raised exactly (raise_degree); at degree 2 the CVs at the ends are not
    dropped but moved half way to the joint's CV; rational curves are blended in homogeneous coordinates.
    ends (first at its end, second at its end): which ends are joined, instead of the closest; per_span: also Blend scales
    each parameter range to its span count (Alias does for surfaces; an inner knot of n copies counts as n spans there)."""
    if a[0] != b[0]:
        if _is_periodic(a) or _is_periodic(b):
            raise ValueError("a closed curve can only be attached to one of the same degree")
        a, b = raise_degree(a, max(a[0], b[0])), raise_degree(b, max(a[0], b[0]))
    tips = lambda c: (np.asarray(c[2][0], dtype=np.float64), np.asarray(c[2][-1], dtype=np.float64))
    a0, a1 = tips(a)
    b0, b1 = tips(b)
    d = [np.linalg.norm(a1 - b0), np.linalg.norm(a1 - b1), np.linalg.norm(a0 - b0), np.linalg.norm(a0 - b1)]
    i = int(np.argmin(d)) if orient else 0          # orient False: a's end meets b's start as given
    if ends is not None:
        i = (0 if ends[0] else 2) + (1 if ends[1] else 0)
    if i in (2, 3):
        a = _reverse_curve(a)
    if i in (1, 3):
        b = _reverse_curve(b)
    p = a[0]
    rational = a[3] is not None or b[3] is not None
    if mode == "BLEND" and insert_spans and 0 < position < 1:
        ka, kb = [float(x) for x in a[1]], [float(x) for x in b[1]]
        ta = ka[-p - 1] - position * (ka[-p - 1] - max(x for x in ka if x < ka[-p - 1] - 1e-12))
        tb = kb[p] + position * (min(x for x in kb if x > kb[p] + 1e-12) - kb[p])
        a, b = insert_knot(a, ta), insert_knot(b, tb)
    ka, kb = [float(x) for x in a[1]], [float(x) for x in b[1]]
    na, nb = len(a[2]), len(b[2])
    Pa, Pb = [tuple(map(float, q)) for q in a[2]], [tuple(map(float, q)) for q in b[2]]
    wa = [1.0] * na if a[3] is None else [float(x) for x in a[3]]
    wb = [1.0] * nb if b[3] is None else [float(x) for x in b[3]]
    if mode == "CONNECT" or per_span:
        def by_spans(k):
            sp = len(k) - 2 * p - 1 if per_span else len(set(k[p:len(k) - p])) - 1
            return [(x - k[0]) * sp / (k[-1] - k[0]) for x in k]
        ka, kb = by_spans(ka), by_spans(kb)
    Ta = ka[-1]
    if mode == "CONNECT":
        la = Ta - max(x for x in ka if x < Ta - 1e-12)
        lb = min(x for x in kb if x > 1e-12)
        Tc = Ta + (la + lb) / 2
        shift = Tc
        A, B = np.array(Pa[-1]), np.array(Pb[0])
        mid = [tuple(map(float, A + (B - A) * j / p)) for j in range(1, p)]
        wm = [wa[-1] + (wb[0] - wa[-1]) * j / p for j in range(1, p)]
        knots = ka[:na] + [Ta] * p + [Tc] * p + [x + shift for x in kb[p + 1:]]
        return p, knots, Pa + mid + Pb, (wa + wm + wb) if rational else None
    if na < p + 1 or nb < p + 1:
        raise ValueError("too few CVs to blend")
    da = (p + 1) // 2
    db = p + 1 - da
    h = lambda q, w: np.append(np.array(q) * w, w)
    J = bias * h(Pa[-1], wa[-1]) + (1 - bias) * h(Pb[0], wb[0])
    mid = [J]
    if p == 2:                                       # Alias: two CVs, beside the joint, for the two of each curve there
        da, db = 2, 2
        mid = [0.5 * (h(Pa[-2], wa[-2]) + J), 0.5 * (J + h(Pb[1], wb[1]))]
    shift = Ta - kb[0]
    knots = ka[:na] + [Ta] + [x + shift for x in kb[p + 1:]]
    pts = Pa[:na - da] + [tuple(map(float, m[:3] / m[3])) for m in mid] + Pb[db:]
    return p, knots, pts, (wa[:na - da] + [float(m[3]) for m in mid] + wb[db:]) if rational else None


class SURFCORE_OT_curve_attach(_Edit, bpy.types.Operator):
    """Attach: two curves into one, as Alias' Object Edit > Attach (Blend: a C2 joint, the ends blended; Connect:
    a straight span between the ends, the shape kept)"""
    bl_idname = "surfcore.curve_attach"
    bl_label = "Attach Curves"
    need = 2
    mode: EnumProperty(name="Type", items=[("BLEND", "Blend", "One C2 joint: the end CVs blended (Alias' default)"),
                                           ("CONNECT", "Connect", "A straight span joins the ends; the curves are kept")],
                       default="BLEND")
    position: FloatProperty(name="Position", default=0.1, min=0.0, max=1.0,
                            description="With Insert Spans: where the knots go, as a fraction of each end span")
    blend_bias: FloatProperty(name="Blend Bias", default=0.5, min=0.0, max=1.0,
                              description="Where the joint goes: 1 at the first curve's end, 0 at the second's")
    insert_spans: BoolProperty(name="Insert Spans", default=False,
                               description="Insert a knot in each end span first, so less of the curves changes")
    keep: BoolProperty(name="Keep Originals", default=False)
    chain_select: chain_select_prop()

    def draw(self, context):
        col = self.layout.column()
        col.prop(self, "mode", expand=True)
        col.prop(self, "position")
        r = col.row()
        r.enabled = self.mode == "BLEND"
        r.prop(self, "blend_bias")
        col.prop(self, "insert_spans")
        col.prop(self, "keep")
        col.prop(self, "chain_select")

    def execute(self, context):
        if self.chain_select:            # one picked curve is enough: its chain is attached
            cs = picked_curves(context)
            if not cs:
                self.report({'INFO'}, f"{self.bl_label}: pick a curve first")
                return {'CANCELLED'}
        else:
            cs = self.curves(context)
            if not cs:
                return {'CANCELLED'}
        # Chain Select: each run attached in run order (running the picked curve's way), then the runs as single
        # curves are (plain geometric meaning, not compared with Alias)
        units = [[(o, False)] for o in cs] if not self.chain_select else [run for run, _closed in chain_runs(context, cs)]
        if len(units) == 1 and len(units[0]) == 1:
            self.report({'INFO'}, f"{self.bl_label}: no curve runs on from {cs[0].name} tangentially")
            return {'CANCELLED'}
        crvs = []
        try:
            for run in units:
                part = None
                for o, rev in run:
                    c = _reverse_curve(world(o)) if rev else world(o)
                    part = c if part is None else attach_curves(part, c, self.mode, self.position, self.blend_bias,
                                                                self.insert_spans, orient=False)
                crvs.append(part)
            crv = crvs[0]
            ends = attach_ends(cs, crvs) if len(crvs) == 2 and not self.chain_select else None
            for c in crvs[1:]:
                crv = attach_curves(crv, c, self.mode, self.position, self.blend_bias, self.insert_spans, ends=ends)
        except ValueError as e:
            self.report({'WARNING'}, str(e))
            return {'CANCELLED'}
        first = units[0][0][0]                   # Alias: the first pick's name; Chain Select: that of its run's first curve
        cs = [first] + [o for run in units for o, _r in run if o != first]
        name = cs[0].name
        ob = new_curve(context, name + " attached", crv, cs[0])
        if not self.keep:
            from .curves import _display_child
            for o in cs:
                d = _display_child(o)
                if d:
                    bpy.data.objects.remove(d)
                bpy.data.objects.remove(o)
            ob.name = name                                    # Alias keeps the first curve's name
        _select(context, [ob])
        return {'FINISHED'}


def isoparm_curve(S, const, t):
    """The exact isoparm of a SurfT: const "U" = the curve at u = t (running along v), "V" = at v = t."""
    du, dv, ku, kv, nu, nv, pts, w = S
    P = np.asarray(pts, dtype=np.float64).reshape(nu, nv, 3)
    W = np.ones((nu, nv)) if w is None else np.asarray(w, dtype=np.float64).reshape(nu, nv)
    if const == "U":
        N = basis_matrix(ku, du, [t])[0]                      # weights over the u index
        Wc = N @ W                                            # (nv,)
        Pc = np.einsum("i,ij,ijk->jk", N, W, P) / Wc[:, None]
        deg, knots = dv, kv
    else:
        N = basis_matrix(kv, dv, [t])[0]
        Wc = W @ N                                            # (nu,)
        Pc = np.einsum("j,ij,ijk->ik", N, W, P) / Wc[:, None]
        deg, knots = du, ku
    rational = w is not None and np.any(np.abs(Wc - Wc[0]) > 1e-12 * max(1.0, abs(Wc[0])))
    return (deg, [float(k) for k in knots], [tuple(map(float, p)) for p in Pc],
            [float(x) for x in Wc] if rational else None)


def fit_fewest_spans(pts, tol, degree=3, most=200):
    """Degree-3 curve through points: the fewest spans whose largest distance to the points is within tol
    (Alias' Duplicate Curve of a curve on surface: alias_check/DUPLICATE_CURVE_2027.md). Each fit moves its
    parameters to the closest points (as Fit Curve): on Alias' test 4 spans within 0.073 mm, as Alias' 4 within
    0.083 mm (a plain chord-length fit needs 5). The plain fit (fast) brackets the span count by doubling and
    halving; the corrected fit needs at most as many spans and is searched by halving below that."""
    sc = _sc()
    P = np.asarray(pts, dtype=np.float64)
    T = [tuple(q) for q in P]
    most = max(1, min(most, len(P) - degree - 1))

    def dev(c):
        return max(float(np.linalg.norm(np.array(sc.curve_closest(c, tuple(q))[1]) - q)) for q in P)

    def plain(s):
        c = sc.curve_fit(T, degree, s)
        return c, dev(c)

    # smallest span count whose plain fit is within tol (doubling, then halving)
    s, hi = 1, None
    while s <= most:
        c, d = plain(s)
        if d <= tol:
            hi = (s, c, d)
            break
        s *= 2
    if hi is None:
        c, d = plain(most)
        hi = (most, c, d)
        if d > tol:
            return (geometric_fit(T, degree, most, 20), most, d)
    lo = max(1, hi[0] // 2 + (1 if hi[0] > 1 else 0))     # hi[0] // 2 failed (or is 0)
    while lo < hi[0]:
        m = (lo + hi[0]) // 2
        c, d = plain(m)
        if d <= tol:
            hi = (m, c, d)
        else:
            lo = m + 1
    # the corrected fit within the bracket [1, plain spans]
    best = hi
    a, b = 1, hi[0]
    while a <= b:
        m = (a + b) // 2
        c = geometric_fit(T, degree, m, 20)
        d = dev(c)
        if d <= tol:
            if m <= best[0]:
                best = (m, c, d)
            b = m - 1
        else:
            a = m + 1
    return (best[1], best[0], best[2])

def _polyline_distance(p, P):
    """Distance from the point p to the polyline P (n x 3)."""
    a, b = P[:-1], P[1:]
    ab = b - a
    L = np.einsum("ij,ij->i", ab, ab)
    t = np.clip(np.einsum("ij,ij->i", p - a, ab) / np.where(L > 0, L, 1.0), 0.0, 1.0)
    return float(np.min(np.linalg.norm(a + ab * t[:, None] - p, axis=1))) if len(P) > 1 else float(np.linalg.norm(P[0] - p))


def trim_edges(sc, S, uv, corner_deg=20.0, also=None):
    """A trim loop (uv polyline of S) split into its edges at the corners (3D turns above corner_deg): a list
    of uv polylines. A loop without corners is one closed edge. also(q): further points that are corners."""
    uv = list(uv)
    if len(uv) > 2 and np.allclose(uv[0], uv[-1]):
        uv = uv[:-1]
    n = len(uv)
    if n < 2:
        return []
    P = np.array(sc.surface_eval(S, uv)[0])
    cos_lim = np.cos(np.radians(corner_deg))
    corners = []
    for i in range(n):
        d0, d1 = P[i] - P[i - 1], P[(i + 1) % n] - P[i]
        l0, l1 = np.linalg.norm(d0), np.linalg.norm(d1)
        if l0 > 0 and l1 > 0 and float(d0 @ d1) / (l0 * l1) < cos_lim or also is not None and also(uv[i]):
            corners.append(i)
    if not corners:
        return [uv + [uv[0]]]
    out = []
    for a, b in zip(corners, corners[1:] + [corners[0] + n]):
        out.append([uv[k % n] for k in range(a, b + 1)])
    return out


def densify_uv(uv, n):
    """About n points along a uv polyline (straight in uv between its points, every original point kept)."""
    uv = np.asarray(uv, dtype=np.float64)
    seg = np.linalg.norm(np.diff(uv, axis=0), axis=1)
    tot = float(seg.sum()) or 1.0
    out = [tuple(uv[0])]
    for k in range(len(seg)):
        m = max(1, int(round(n * seg[k] / tot)))
        for j in range(1, m + 1):
            out.append(tuple(uv[k] + (uv[k + 1] - uv[k]) * j / m))
    return out


class SURFCORE_OT_curve_duplicate(bpy.types.Operator):
    """Duplicate Curve (Alias): free 3D curves from picked curves (a copy), curves on surface (fitted to the fit
    tolerance), surface edges (Pick > Edge, exact) and isoparms (pick a surface where the isoparm should be:
    the exact isoparm through that point)"""
    bl_idname = "surfcore.curve_duplicate"
    bl_label = "Duplicate Curve"
    bl_options = {'REGISTER', 'UNDO'}
    fit_tol: FloatProperty(name="Fit Tolerance", default=1e-4, min=1e-9, unit='LENGTH',
                           description="Curves on surface: the free curve lies this close to them (Alias: 0.1 mm)")
    isoparm: EnumProperty(name="Isoparm", default="AUTO", items=[
        ("AUTO", "Auto", "A click on a trim edge duplicates the edge; elsewhere the isoparm through the click, in the "
                         "direction of the drawn isoparm nearest to it (as clicking in Alias)"),
        ("U", "Constant U", "The isoparm at the clicked u (running along v)"),
        ("V", "Constant V", "The isoparm at the clicked v (running along u)")])
    parameter: FloatProperty(name="Parameter", default=0.5, min=0.0, max=1.0,
                             description="Where the isoparm lies (0..1 of the surface's range) when the surface was not "
                                         "picked by a click (e.g. from a script)")
    duplicate_type: EnumProperty(name="Duplicate Type", default="NONE", items=[
        ("NONE", "No rebuild", "The curve as it is (curves on surface and trim edges: the fewest spans within the "
                               "Fit Tolerance)"),
        ("CURVATURE", "Curvature", "Spans halved where the curve is farther than the Tolerance"),
        ("REDUCE", "Reduce spans", "The fewest spans within the Tolerance"),
        ("DEL_MULTI", "Del multi-knots", "Repeated interior knots become simple"),
        ("UNIFORM", "Uniform knots", "Even knots, the given number of spans"),
        ("MATCH", "Match knots", "The degree and knot spacing of the last picked curve (which is not duplicated)")])
    tolerance: FloatProperty(name="Tolerance", default=0.001, min=1e-9, unit='LENGTH', precision=4,
                             description="Curvature / Reduce spans: largest distance to the original (Alias: 1 mm)")
    max_spans_type: EnumProperty(name="Max Spans Type", default="RELATIVE", items=[
        ("RELATIVE", "Relative", "At most Max Spans Factor times the spans of the plain duplicate"),
        ("ABSOLUTE", "Absolute", "At most Max Spans Factor spans")])
    max_spans_factor: FloatProperty(name="Max Spans Factor", default=5.0, min=1.0, max=1000.0)
    spans: IntProperty(name="Number of Spans", default=3, min=1, max=500)
    change_degree: BoolProperty(name="Change Degree", default=False)
    degree: IntProperty(name="Degree", default=3, min=1, max=9)
    chain_select: BoolProperty(name="Chain Select", default=False,
                               description="Picking a curve also duplicates the curves joined to it tangentially "
                                           "(Alias' Control Options; default off)")
    interactive: BoolProperty(name="Interactive", default=False,
                              description="Alias: any isoparm, not only a drawn one. The click on the surface picks it "
                                          "(Parameter starts there); drag the Parameter slider to move it (Alias' "
                                          "pref mo_dupl_interactive: off)")
    auto_update: BoolProperty(name="Auto Update", default=True,
                              description="Changed options rebuild the duplicate at once; off: only when Update is "
                                          "pressed (Alias' Auto Update / Update buttons)")
    update: BoolProperty(name="Update", default=False, options={'SKIP_SAVE'},
                         description="Apply the changed options (with Auto Update off)")
    minmax_display: BoolProperty(name="MinMax Display", default=False,
                                 description="A min / max deviation comb locator between the original and the "
                                             "duplicate (Alias: MinMax Display)")
    smoothing: BoolProperty(name="Smoothing", default=False,
                            description="After duplicating, the Smooth tool starts on the new curves (Alias: "
                                        "Smoothing switches to the Smooth tool)")
    sc_applied: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    sc_param_clicked: BoolProperty(options={'HIDDEN', 'SKIP_SAVE'})
    sc_const: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    OPTIONS = ("fit_tol", "isoparm", "parameter", "duplicate_type", "tolerance", "max_spans_type", "max_spans_factor",
               "spans", "change_degree", "degree", "chain_select", "interactive", "minmax_display", "smoothing")

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "duplicate_type")
        t = self.duplicate_type
        if t in ("CURVATURE", "REDUCE"):
            lay.prop(self, "tolerance")
        if t == "CURVATURE":
            lay.prop(self, "max_spans_type")
            lay.prop(self, "max_spans_factor")
        if t == "UNIFORM":
            lay.prop(self, "spans")
        if t in ("CURVATURE", "UNIFORM"):
            lay.prop(self, "change_degree")
            if self.change_degree:
                lay.prop(self, "degree")
        lay.prop(self, "fit_tol")
        lay.prop(self, "isoparm")
        lay.prop(self, "interactive")
        if self.interactive:
            lay.prop(self, "parameter", slider=True)
        lay.prop(self, "chain_select")
        lay.prop(self, "minmax_display")
        lay.prop(self, "smoothing")
        row = lay.row()
        row.prop(self, "auto_update")
        if not self.auto_update:
            row.prop(self, "update", toggle=True)

    def _rebuild(self, crv, pts, ref):
        """The Duplicate Type applied to a duplicated curve; pts: the points it was fitted to (curves on surface,
        trim edges) or None. Returns (curve, note)."""
        t = self.duplicate_type
        if t == "NONE":
            return crv, ""
        fitted = pts is not None
        spans0 = max(len(set(crv[1])) - 1, 1)
        deg = self.degree if self.change_degree else crv[0]
        if not fitted and t in ("CURVATURE", "REDUCE", "UNIFORM"):
            # a picked curve: Rebuild Curve's exact rules (Alias 2027.1 gives the same knots and CVs, 2026-12-15:
            # alias_check/DUPLICATE_CURVE_2027.md); Uniform knots are numbered 0 .. spans as Alias does
            if t == "CURVATURE":
                most = int(math.floor(self.max_spans_factor * (periodic_spans(crv) if self.max_spans_type == "RELATIVE"
                                                               else 1) + 1e-9))
                c = curvature_rebuild(crv, self.tolerance, max(most, 1))
                return c, f"Curvature: {periodic_spans(c)} span(s)"
            if t == "REDUCE":
                c = reduce_spans(crv, self.tolerance)
                return c, f"Reduce spans: {periodic_spans(c)} span(s)"
            c = (uniform_rebuild_periodic(crv, deg, self.spans) if _is_periodic(crv)
                 else uniform_rebuild(crv, deg, self.spans))
            return _integer_knots(c), f"Uniform knots: {self.spans} span(s)"
        if pts is None:
            pts = _sc().curve_polyline(crv, 40)
        P = np.asarray(pts, dtype=np.float64)
        if t == "CURVATURE":
            most = self.max_spans_factor * (spans0 if self.max_spans_type == "RELATIVE" else 1)
            k = [float(x) for x in crv[1]]
            k = [(x - k[0]) / ((k[-1] - k[0]) or 1.0) for x in k]
            inner = k[crv[0] + 1:len(k) - crv[0] - 1]
            k = [0.0] * (deg + 1) + inner + [1.0] * (deg + 1)
            c, n, d = curvature_fit(P, deg, self.tolerance, k, max(int(most), 1))
            return c, f"Curvature: {n} span(s)"
        if t == "REDUCE":
            fit = fit_fewest_spans(P, self.tolerance, degree=crv[0])
            return (fit[0], f"Reduce spans: {fit[1]} span(s)") if fit is not None else (crv, "")
        if t == "DEL_MULTI":
            return delete_multi_knots(crv), "Del multi-knots"
        if t == "UNIFORM":
            return _integer_knots(geometric_fit(P, deg, self.spans)), f"Uniform knots: {self.spans} span(s)"
        if ref is not None:
            return match_knots(crv, ref), "Match knots"
        return crv, ""

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def _isoparm(self, context, ob):
        from . import surface_tuple
        from .isoparms import iso_values, precision_of
        from .surftools import _pick_where
        sc = _sc()
        S = surface_tuple(ob, world=True)
        du, dv, ku, kv = S[0], S[1], S[2], S[3]
        u0, u1, v0, v1 = ku[du], ku[-du - 1], kv[dv], kv[-dv - 1]
        at = _pick_where.get(ob.name)
        if at is not None:
            u, v, _d = sc.surface_closest(S, tuple(map(float, at)))
        else:
            u, v = u0 + (u1 - u0) * self.parameter, v0 + (v1 - v0) * self.parameter
        const = self.isoparm
        if const == "AUTO":
            if at is None and self.interactive and self.sc_param_clicked:
                const = self.sc_const or "U"
            elif at is None:
                const = "U"
            else:
                # 3D distance from the click to the nearest drawn isoparm of each direction
                h = 1e-6
                p = lambda a, b: np.array(sc.surface_eval(S, [(a, b)])[0][0])
                su = np.linalg.norm(p(min(u + h, u1), v) - p(max(u - h, u0), v)) / (min(u + h, u1) - max(u - h, u0))
                sv = np.linalg.norm(p(u, min(v + h, v1)) - p(u, max(v - h, v0))) / (min(v + h, v1) - max(v - h, v0))
                prec = precision_of(ob)
                dist_u = min(abs(u - x) for x in iso_values(ku, du, prec)) * su
                dist_v = min(abs(v - x) for x in iso_values(kv, dv, prec)) * sv
                const = "U" if dist_u <= dist_v else "V"
        if self.interactive:
            lo, hi = (u0, u1) if const == "U" else (v0, v1)
            if not self.sc_param_clicked and at is not None:
                # the click picks the isoparm; from then on the Parameter (the slider: Alias' drag) places it
                self.parameter = min(max(((u if const == "U" else v) - lo) / ((hi - lo) or 1.0), 0.0), 1.0)
                self.sc_param_clicked = True
            self.sc_const = const
            t = lo + (hi - lo) * self.parameter
            if const == "U":
                u = t
            else:
                v = t
        return isoparm_curve(S, const, u if const == "U" else v), const, (u if const == "U" else v)

    @staticmethod
    def _pick_radius(context, ob):
        """The pick radius at the click as a length: Pick > Edge's 14 pixels in the 3D view; without a view (a
        script) 2 % of the surface's size."""
        from .edges import PICK_RADIUS_PX
        from .surftools import _pick_where
        at = _pick_where.get(ob.name)
        region, rv3d = getattr(context, "region", None), getattr(context, "region_data", None)
        if at is not None and region is not None and rv3d is not None and getattr(region, "type", "") == 'WINDOW':
            from . import viewmath as view3d_utils
            from mathutils import Vector
            p = Vector(at)
            q = view3d_utils.location_3d_to_region_2d(region, rv3d, p)
            if q is not None:
                r = view3d_utils.region_2d_to_location_3d(region, rv3d, q + Vector((PICK_RADIUS_PX, 0.0)), p)
                return float((r - p).length)
        from . import surface_tuple
        P = np.array(surface_tuple(ob, world=True)[6], dtype=np.float64)    # the world CVs
        return 0.02 * float(np.linalg.norm(P.max(0) - P.min(0))) if len(P) else 0.0

    def _trim_edge(self, ob, S):
        """The trim edge of a trimmed surface nearest to the click: (uv polyline, 3D distance) or None. A trim loop
        is split into edges where it turns by more than 20 degrees (Alias' trim edges run between vertices)."""
        from .importing import TRIM_KEY
        from .surftools import _pick_where
        at = _pick_where.get(ob.name)
        if at is None or TRIM_KEY not in ob:
            return None
        try:
            loops = json.loads(ob[TRIM_KEY])["loops"]
        except (ValueError, KeyError):
            return None
        best = None
        for lp in loops:
            uv = [tuple(map(float, q[:2])) for q in lp]
            for seg in trim_edges(_sc(), S, uv):
                P = np.array(_sc().surface_eval(S, densify_uv(seg, 200))[0])
                d = _polyline_distance(np.array(at, dtype=np.float64), P)
                if best is None or d < best[1]:
                    best = (seg, d)
        return best

    def execute(self, context):
        now = {k: getattr(self, k) for k in self.OPTIONS}
        hold = None
        if not self.auto_update and not self.update and self.sc_applied:
            try:
                hold = json.loads(self.sc_applied)
            except ValueError:
                hold = None
        if hold:
            for k, v in hold.items():
                if k in now:
                    setattr(self, k, v)
        try:
            res = self._execute(context)
        finally:
            if hold:
                for k, v in now.items():
                    setattr(self, k, v)
        if not hold:
            self.sc_applied = json.dumps({k: getattr(self, k) for k in self.OPTIONS})
        self.update = False
        if hold:
            self.report({'INFO'}, "Duplicate Curve: options changed; press Update to apply them (Auto Update off)")
        return res

    def _execute(self, context):
        from . import is_surface, mm_per_unit, surface_tuple
        from .edges import picked
        from .surfedit import COS_KEY, sworld
        from .pointedge import points_in
        from .trimedge import is_trim, label, outline
        made, notes = [], []
        sources = []                    # (new curve, what it was made from: a curve or a surface) for MinMax Display
        curves = picked_curves(context)
        ref = None
        if self.duplicate_type == "MATCH":
            if not curves:
                self.report({'WARNING'}, "Match knots: pick the curves to duplicate, then the curve whose knots "
                                         "they take")
                return {'CANCELLED'}
            ref, curves = world(curves[-1]), curves[:-1]
        if self.chain_select:                   # Alias: the curves tangent-continuous with a picked one come too
            from .trimtool import chain_of
            ref_ob = picked_curves(context)[-1] if ref is not None else None
            out = []
            for o in curves:
                for c in [o] + chain_of(context, o):
                    if c not in out and c is not ref_ob:
                        out.append(c)
            curves = out

        def add(name, crv, like, pts=None, kind="curve"):
            # Alias 2027.1 names a duplicated curve "rebuild<name>" and every other duplicate (curve on surface,
            # edge, isoparm, trim edge) "rebuildCurve"; sc_duplicate keeps what it was made from
            try:
                crv, note = self._rebuild(crv, pts, ref)
            except (ValueError, np.linalg.LinAlgError) as e:   # e.g. "Curvature rebuild failed" (Alias' message)
                note = f"{e}; not rebuilt"
            if note:
                notes.append(f"{name}: {note}")
            plain = kind == "curve" and self.duplicate_type == "NONE"      # a rebuilt one is "rebuildCurve" too
            made.append(new_curve(context, f"rebuild{like.name}" if plain else "rebuildCurve", crv, like))
            made[-1]["sc_duplicate"] = json.dumps({"from": like.name, "kind": kind})
            sources.append((made[-1], like))

        for o in curves:
            crv = world(o)
            st = json.loads(o[COS_KEY]) if COS_KEY in o else None
            surf = object_named(st["surface"]) if st else None
            pts = None
            if surf is not None and is_surface(surf) and len(st.get("uv", [])) >= 2:
                pts = _sc().surface_eval(sworld(surf), [tuple(p) for p in st["uv"]])[0]
                fit = fit_fewest_spans(pts, self.fit_tol)
                if fit is not None:
                    crv = fit[0]
                    notes.append(f"{o.name}: {fit[1]} span(s), within {fit[2] * mm_per_unit(context.scene):.3g} mm")
            add(o.name, crv, o, pts, "curve on surface" if st else "curve")
        edges = [e for e in picked(context.scene) if e[0] in bpy.data.objects]
        for name, e in edges:
            ob = bpy.data.objects[name]
            if points_in([["E", name, e]]):
                self.report({'WARNING'}, f"Duplicate Curve: the {label(e)} of {name} has no length")
                continue
            crv, pts = outline(name, e, self.fit_tol)
            add(f"{name} {label(e)}", crv, ob, pts, kind="trim edge" if is_trim(e) else f"edge {e}")
        edged = {name for name, _e in edges}
        for ob in context.selected_objects:
            if is_surface(ob) and not ob.get("sc_display") and ob.name not in edged:
                crv, const, t = self._isoparm(context, ob)
                trim = self._trim_edge(ob, surface_tuple(ob, world=True)) if self.isoparm == "AUTO" else None
                if trim is not None and trim[1] <= self._pick_radius(context, ob):
                    # the click is nearer to a trim edge: a free curve from it, fitted as a curve on surface
                    S = surface_tuple(ob, world=True)
                    pts = _sc().surface_eval(S, densify_uv(trim[0], 400))[0]
                    fit = fit_fewest_spans(pts, self.fit_tol)
                    if fit is not None:
                        notes.append(f"{ob.name}: trim edge, {fit[1]} span(s), within "
                                     f"{fit[2] * mm_per_unit(context.scene):.3g} mm")
                        add(f"{ob.name} trim edge", fit[0], ob, pts, "trim edge")
                        continue
                add(f"{ob.name} iso {const.lower()}", crv, ob, kind=f"isoparm {const}")
                notes.append(f"{ob.name}: isoparm {const} = {t:.4g}")
        if not made and edges:
            return {'CANCELLED'}
        if not made:
            self.report({'INFO'}, "Duplicate Curve: pick curves, curves on surface, surfaces (the isoparm where "
                                  "clicked) or surface edges (Pick > Edge)")
            return {'CANCELLED'}
        if self.minmax_display:
            for new, src in sources:
                minmax_locator(context, new, src, notes)
        _select(context, made)
        if self.smoothing:
            start_smooth_later([o.name for o in made])
        self.report({'INFO'}, f"Duplicate Curve: {len(made)} curve(s)" + (f" ({'; '.join(notes)})" if notes else ""))
        return {'FINISHED'}


def _integer_knots(crv):
    """The same curve with uniform knots renumbered 0, 1, .. spans (Alias' Duplicate Curve > Uniform knots)."""
    d, k, P, w = crv
    a, b = float(k[d]), float(k[-d - 1])
    n = max(len(set(k[d:len(k) - d])) - 1, 1)
    return (d, [(float(x) - a) * n / ((b - a) or 1.0) for x in k], P, w)


def minmax_locator(context, new, src, notes):
    """Duplicate Curve's MinMax Display (Alias): a live min / max deviation comb locator from the duplicate to what it
    was made from (a curve or curve on surface: curve to curve; an isoparm, edge or trim edge: curve to surface)."""
    from . import is_surface
    from .diagnose import make_deviation
    opts = {"min": True, "max": True, "mean": False, "comb": True}
    if is_surface(src):
        live = {"tool": "CS", "inputs": [new.name, src.name], "opts": opts}
    else:
        live = {"tool": "CC", "inputs": [new.name, src.name], "length": "TRUE", "opts": opts, "t0": 0.0, "t1": 1.0}
    ob, summary = make_deviation(context, f"{new.name}_minmax", live)
    if ob is None:
        notes.append(f"{new.name}: no MinMax Display ({summary})")


def start_smooth_later(names):
    """Duplicate Curve's Smoothing (Alias: switches to the Smooth tool): the Smooth tool on the new curves, started from
    a timer after Duplicate Curve returned (in a 3D view, so its options window shows)."""
    def run():
        obs = [object_named(n) for n in names]
        obs = [o for o in obs if o is not None]
        if not obs:
            return None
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
                        from . import remember_selection
                        vl = bpy.context.view_layer
                        for o in bpy.context.selected_objects:
                            o.select_set(False)
                        for o in obs:
                            o.select_set(True)
                        vl.objects.active = obs[-1]
                        remember_selection(vl)  # else the display / cage sync takes the change back
                        bpy.ops.surfcore.curve_smooth('INVOKE_DEFAULT')
                    except RuntimeError as e:
                        print(f"surfcore: Duplicate Curve Smoothing: {e}")
                return None
        return None
    bpy.app.timers.register(run, first_interval=0.05)


class SURFCORE_OT_curve_fit(bpy.types.Operator):
    """Fit Curve: a smooth curve along each picked curve or surface edge (also trim edges), or through the vertices of a picked mesh, by
    Alias' fitter. As Alias' control window: Curve Name, Curvature (a curvature comb locator on the new curve, off), Deviation (a locator at
    the largest distance from the source, on), Degree 3, Spans 1, Create History (on). Drag the arrows at a fit's ends (with history; Start /
    End) to fit a part only; then a click on the rest of the curve or on another curve fits that too, a click on another fit or a fitted curve
    opens that fit.
    Reset deletes the fits of the curve. Surfcore's own, not in Alias: Join Curves, one curve through all picked ones"""
    bl_idname = "surfcore.curve_fit"
    bl_label = "Fit Curve"
    bl_options = {'REGISTER', 'UNDO'}
    curve_name: bpy.props.StringProperty(name="Curve Name", default="fit_curve")
    curvature: BoolProperty(name="Curvature", default=False,
                            description="Show a curvature comb locator on the new curve (Alias: off)")
    deviation: BoolProperty(name="Deviation", default=True,
                            description="Show a locator at the largest distance between the new curve and the source "
                                        "(Alias: on)")
    degree: IntProperty(name="Degree", default=3, min=1, max=9)
    spans: IntProperty(name="Spans", default=1, min=1, max=200)  # Alias: degree 3, 1 span
    history: BoolProperty(name="Create History", default=True,
                          description="The fit follows when the picked curves change (Alias default; not for meshes)")
    join: BoolProperty(name="Join Curves", default=False,
                       description="One curve through all picked curves, end to end in the order of the picks (not in Alias, "
                                   "where every picked curve gets its own fit)")
    # (Start and End belong to one result: the next run fits the whole curve again)
    start: FloatProperty(name="Start", default=0.0, min=0.0, max=1.0, precision=4, subtype='FACTOR', options={'SKIP_SAVE'},
                         description="Fit from here on each picked curve (fraction of its parameter range; not with Join Curves)")
    end: FloatProperty(name="End", default=1.0, min=0.0, max=1.0, precision=4, subtype='FACTOR', options={'SKIP_SAVE'},
                       description="Fit up to here on each picked curve (fraction of its parameter range; not with Join Curves)")
    # several curves: the ranges their arrows were dragged to, {"inputs": [["C", curve, start, end] | ["E", surface, edge, start, end]]};
    # Start and End are those of the curves not listed
    ranges: StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})
    fit_rule: bpy.props.StringProperty(default=curvefit.RULE, options={'HIDDEN', 'SKIP_SAVE'})      # ("": fits made before 2026-12-29)
    META_KEEP = ("start", "end", "ranges", "fit_rule")

    def draw(self, context):
        L = self.layout
        L.prop(self, "curve_name")
        L.prop(self, "curvature")
        L.prop(self, "deviation")
        L.prop(self, "degree")
        L.prop(self, "spans")
        L.prop(self, "history")
        L.prop(self, "join")
        col = L.column(align=True)
        col.active = not self.join
        if self.ranges and not self.join:
            theirs = [r[0] for r in fit_ranges(self.ranges)]
            col.label(text=", ".join(n for n in json.loads(self.sc_inputs or "[]") if n not in theirs) or "The dragged edge")
        col.prop(self, "start")
        col.prop(self, "end")
        L.operator("surfcore.curve_fit_reset", text="Reset")

    def execute(self, context):
        import json
        from .edges import set_picked
        from .surftools import BUILD_KEY
        from .trimedge import picked_with
        from .units import mm_per_unit
        pts = []
        cs = picked_curves(context)
        meshes = [o for o in context.selected_objects if o.type == 'MESH' and not any(k in o for k in ("sc_display", "sc_curve", "sc_surface"))]
        cs += picked_with(context, cs or meshes)[0]         # (surface name, edge): surface edges, also trim edges
        name = self.curve_name.strip() or "fit_curve"
        if cs:
            t0, t1 = sorted((self.start, self.end))
            runs = [cs] if self.join else [[o] for o in cs]     # Alias: each picked curve gets its own fit
            if len(runs[0]) == 1 and t1 - t0 < 1e-6:
                self.report({'INFO'}, "Fit Curve: Start and End are the same")
                return {'CANCELLED'}
            fits, bad, own = [], [], fit_ranges(self.ranges)
            for run in runs:
                try:
                    rng = own.get(fit_key(run[0]), (t0, t1)) if len(run) == 1 else (0.0, 1.0)
                    fits.append((run, rng, *fit_from_curves(run, self.degree, self.spans, rng, self.fit_rule)))
                except (ValueError, np.linalg.LinAlgError) as e:
                    bad.append(f"{fit_key(run[0])[0]}: {e}" if len(runs) > 1 else str(e))
            obs = []
            for run, rng, c, _dev in fits:
                ob = new_curve(context, name, c)
                n_edges = sum(isinstance(o, tuple) for o in run)
                if self.history and (len(run) == 1 or not n_edges):         # (joined edges: no history)
                    ob[BUILD_KEY] = json.dumps({"tool": "FIT", **({"curves": [], "surfaces": [run[0][0]], "edge": run[0][1]} if n_edges else
                                                                  {"curves": [o.name for o in run]}), "degree": self.degree,
                                                "spans": self.spans, "range": list(rng) if len(run) == 1 else [t0, t1],
                                                **fit_keys(self.fit_rule)})
                fit_locators(context, ob, run, rng, self.deviation, self.curvature)
                obs.append(ob)
            if not obs:
                self.report({'WARNING'}, "Fit Curve: " + "; ".join(bad[:3]))
                return {'CANCELLED'}
            _select(context, obs)
            set_picked(context.scene, [])
            if len(obs) == len(cs) and self.history:        # Alias: arrow manipulators at both ends of each fit
                from .meshman import made as start_manipulators
                start_manipulators(self, obs[0])
            dev = max(f[3] for f in fits) * mm_per_unit(context.scene)
            text = ("Fit Curve: " + (f"{len(obs)} curves, " if len(obs) > 1 else "") + f"degree {self.degree}, {self.spans} span(s), "
                    f"max={dev:.4f} mm" + (", history" if BUILD_KEY in obs[0] else ""))
            wide = [(fit_beyond(run[0], rng, c), dev_) for run, rng, c, dev_ in fits if len(run) == 1]
            wide = max([w for w, dev_ in wide if w > 2.0 * dev_ + fit_tolerance()], default=0.0) * mm_per_unit(context.scene)
            if wide:                                    # (max is measured from the target to the fit, as Alias' Deviation)
                text += f"; it runs up to {wide:.1f} mm away from the curve: try more spans or a higher degree"
            if bad:
                self.report({'WARNING'}, f"{text}; no fit for {'; '.join(bad[:3])}")
            elif wide:
                self.report({'WARNING'}, text)
            else:
                self.report({'INFO'}, text)
            return {'FINISHED'}
        for o in meshes:
            M = o.matrix_world
            pts += [tuple(M @ v.co) for v in o.data.vertices]
        if len(pts) < self.degree + self.spans:
            self.report({'INFO'}, "Pick curves or surface edges (Pick > Edge), or a mesh with enough vertices (in order)")
            return {'CANCELLED'}
        try:
            c, _far = curvefit.fit(curvefit.PointSource(pts), self.degree, self.spans, fit_tolerance(self.fit_rule), rule=self.fit_rule)
        except (ValueError, np.linalg.LinAlgError) as e:
            self.report({'WARNING'}, str(e))
            return {'CANCELLED'}
        dev = max(float(np.linalg.norm(np.array(_sc().curve_closest(c, tuple(p))[1]) - np.array(p))) for p in pts)
        ob = new_curve(context, name, c)
        fit_locators(context, ob, [], (0.0, 1.0), False, self.curvature)
        _select(context, [ob])
        self.report({'INFO'}, f"Fit Curve: degree {self.degree}, {self.spans} span(s), max={dev * mm_per_unit(context.scene):.4f} mm")
        return {'FINISHED'}


def fit_key(src):
    """(name, edge or None) of a target of Fit Curve: a curve object or a picked edge (surface name, edge)."""
    return src if isinstance(src, tuple) else (src.name, None)


def fit_ranges(text):
    """The option `ranges` as {(name, edge or None): (start, end)}."""
    try:
        rows = json.loads(text)["inputs"] if text else []
    except (ValueError, KeyError):
        rows = []
    return {(r[1], r[2] if r[0] == "E" else None): (float(r[-2]), float(r[-1])) for r in rows}


def fit_target(src):
    """The curve (world) that is fitted: a curve object's, or a picked edge's."""
    if isinstance(src, tuple):
        from .trimedge import curve
        return curve(*src)
    return world(src)


def fit_sources(spec):
    """The targets of a fit's history: curve objects, or the edge (surface name, edge). A missing one raises ValueError."""
    if spec.get("edge"):
        if object_named(spec["surfaces"][0]) is None:
            raise ValueError("the surface is missing")
        return [(spec["surfaces"][0], spec["edge"])]
    out = [object_named(n) for n in spec["curves"]]
    if any(c is None for c in out):
        raise ValueError("an input curve is missing")
    return out


def fits_of(key):
    """The fits with history of one target (`fit_key`), each of it alone: [(start, end, object)], along the target."""
    from .nametable import with_keys
    from .surftools import BUILD_KEY
    out = []
    for o in with_keys((BUILD_KEY,)):
        if '"FIT"' in o[BUILD_KEY]:
            sp = json.loads(o[BUILD_KEY])
            if sp.get("tool") == "FIT" and key == ((sp["surfaces"][0], sp["edge"]) if sp.get("edge") else
                                                   (sp["curves"][0], None) if len(sp["curves"]) == 1 else None):
                out.append((*map(float, sp.get("range", (0.0, 1.0))), o))
    return sorted(out, key=lambda x: x[:2])


class SURFCORE_OT_curve_fit_reset(bpy.types.Operator):
    """Fit Curve's Reset (Alias): all fits of the current target curve are deleted, with their locators; the target is picked. A fit that
    something else is built from stays"""
    bl_idname = "surfcore.curve_fit_reset"
    bl_label = "Reset Fit Curve"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from .curveman import current_fit
        from .edges import set_picked
        from .measure import LOC_KEY
        from .surftools import history_plan
        ob = current_fit(context)
        if ob is None:
            self.report({'INFO'}, "Reset: pick a curve made by Fit Curve (with history)")
            return {'CANCELLED'}
        try:
            src = fit_sources(json.loads(ob["sc_build"]))[0]
        except ValueError as e:
            self.report({'WARNING'}, f"Reset: {e}")
            return {'CANCELLED'}
        fits = [o for _a, _b, o in fits_of(fit_key(src))]
        used = {o.name for o in fits if set(history_plan([o.name])) - {o.name}}
        gone = {o.name for o in fits} - used
        for o in list(bpy.data.objects):
            if o.name not in gone and LOC_KEY in o and gone & set((json.loads(o[LOC_KEY]).get("live") or {}).get("inputs") or ()):
                bpy.data.objects.remove(o)
        for n in gone:
            for c in list(bpy.data.objects[n].children):
                if c.get("sc_display"):
                    bpy.data.objects.remove(c)
            bpy.data.objects.remove(bpy.data.objects[n])
        if isinstance(src, tuple):
            _select(context, [])
            set_picked(context.scene, [src])
        else:
            _select(context, [src])
        self.report({'WARNING'} if used else {'INFO'}, f"Fit Curve: {len(gone)} fit(s) of {fit_key(src)[0]} deleted"
                    + (f"; {', '.join(sorted(used))} stays, something is built from it" if used else ""))
        return {'FINISHED'}


def fit_locators(context, fit, sources, rng, deviation, curvature):
    """Alias' Fit Curve locators: Deviation (the largest distance from the source, over the fitted range, to the new
    curve; a live locator that follows both) and Curvature (a comb on the new curve)."""
    from .diagnose import make_deviation
    if deviation:
        for src in sources:
            name, edge = fit_key(src)
            make_deviation(context, f"{fit.name}_deviation",
                           {"tool": "CC", "inputs": [name, fit.name], **({"edge": edge} if edge else {}), "length": "TRUE",
                            "opts": {"min": False, "max": True, "mean": False, "comb": False},
                            "t0": float(rng[0]), "t1": float(rng[1])})
    if curvature:
        make_deviation(context, f"{fit.name}_curvature",
                       {"tool": "CURV", "inputs": [fit.name],
                        "opts": {"display": "CURVATURE", "scale": 1.0, "samples": 50, "modify_range": False,
                                 "start": 0.0, "end": 1.0, "threshold": False, "min_radius": 0.0003,
                                 "max_radius": 10.0}}, kind="CURVATURE")


def _range_points(crv, t0, t1, per_span=30):
    """Points of a curve between the fractions t0 .. t1 of its parameter range, about per_span per span."""
    a, b = _domain(crv)
    d, kn = crv[0], crv[1]
    inside = [x for x in kn[d:len(kn) - d] if a + (b - a) * t0 < x < a + (b - a) * t1]
    n = max(2 * per_span, per_span * (len(set(inside)) + 1))
    return [tuple(p) for p in dense.along(crv, [a + (b - a) * (t0 + (t1 - t0) * i / n) for i in range(n + 1)])[:, 0].tolist()]


def fit_tolerance(rule="", mm=None):
    """Alias' limit for Fit Curve and Project > Curve Fit (within it the fitter stops) in scene units: Construction Options >
    Curve Fit Distance, here the scene's position tolerance (0.01 mm), or `mm`, the one a history was made with ("fit_tol").
    rule: the history's "fit_rule"; "" (fits made before 2026-12-29): 0.1 mm (alias_check/FIT_CURVE_2027.md)."""
    from .units import mm_per_unit
    k = mm_per_unit(bpy.context.scene)
    if not rule:
        return 0.1 / k
    return max(float(mm) if mm else float(getattr(bpy.context.scene, "surfcore_tol_position", 0.0)) * k, 0.001) / k


def fit_keys(rule):
    """What a history of Fit Curve or Curve Fit holds about its fitter ({} for one made before 2026-12-29)."""
    from .units import mm_per_unit
    return {"fit_rule": rule, "fit_tol": round(fit_tolerance(rule) * mm_per_unit(bpy.context.scene), 6)} if rule else {}


def fit_beyond(src, rng, c):
    """How far the fit c itself goes from the part rng of its target. (Alias' rule measures only from the target to the fit, so a fit
    of few spans to a strongly bent curve can run far out and back; also in Alias, see FIT_CURVE_2027.md.)"""
    from .curvefit import Basis, CurveSource
    F = Basis(c[0], c[1])
    P = F(np.linspace(F.a[0], F.end, 201)) @ np.array(c[2], float)
    S = CurveSource(fit_target(src), rng)(np.linspace(0.0, 1.0, 401))
    return float(np.sqrt(((P[:, None] - S[None]) ** 2).sum(-1).min(1)).max())


def fit_from_curves(cs, degree, spans, rng=(0.0, 1.0), rule=curvefit.RULE, mm=None):
    """Fit Curve on curves with Alias' fitter (curvefit.py). With one curve the fit gets that curve's parameter range
    (Alias: fit_curve's knots 0 .. 3 for a 3-span source), or the part Start .. End of it (`rng`, fractions; the fit's
    knots then span that part's parameters). Several curves are joined end to end in pick order (not compared). rule: the
    history's "fit_rule" ("" without it), mm: its "fit_tol" (None: the scene's tolerance).
    Returns (curve, largest distance of the source from it)."""
    if len(cs) == 1:
        w = fit_target(cs[0])
        c, far = curvefit.fit(curvefit.CurveSource(w, rng), degree, spans, fit_tolerance(rule, mm), rule=rule)
        pts = _range_points(w, *rng)
        a, b = _domain(w)
        c = _map_knots(c, a + (b - a) * rng[0], a + (b - a) * rng[1])
    else:
        pts = []
        for o in cs:
            p = _sc().curve_polyline(fit_target(o), 30)
            if pts and np.linalg.norm(np.array(p[0]) - np.array(pts[-1])) > np.linalg.norm(np.array(p[-1]) - np.array(pts[-1])):
                p = list(reversed(p))
            pts += [tuple(q) for q in (p if not pts else p[1:])]
        c, far = curvefit.fit(curvefit.PointSource(pts), degree, spans, fit_tolerance(rule, mm), rule=rule)
    dev = max(float(np.linalg.norm(np.array(q) - np.array(p))) for (_u, q), p in zip(_sc().curve_closest_many(c, [tuple(p) for p in pts]), pts))
    return c, max(dev, far)


def project_curve_fit(pts, degree, spans, tol=None, uv=None, rule=curvefit.RULE):
    """Project > Create Curves > Curve Fit (Alias): the curve of the given degree and uniform spans through the points
    of the projected curve (dense and in order, in scene units), by the same fitter as Fit Curve with its samples at
    equal arc lengths. tol: fit_tolerance unless given. uv: the points' surface parameters; where they run along one
    straight line (a straight curve on an extrusion, for instance) the samples are equal steps of it, as in Alias,
    whose curve on surface is then a line. Returns (curve with knots 0 .. length in cm, as Alias, largest
    distance)."""
    from .units import mm_per_unit
    at = None
    if uv is not None:
        q = np.asarray(uv, dtype=np.float64)
        d = q[-1] - q[0]
        size = float(np.linalg.norm(d))
        if size > 1e-9:
            s = (q - q[0]) @ d / size ** 2
            off = np.abs((q - q[0]) @ np.array([-d[1], d[0]])).max() / size ** 2
            if off < 1e-6 and (np.diff(s) > 0.0).all():
                at = s
    c, far = curvefit.fit(curvefit.PointSource(pts, 2000, at), degree, spans, fit_tolerance(rule) if tol is None else tol,
                          by_arc=at is None, rule=rule)
    P = np.asarray(pts, dtype=np.float64)
    length = float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum()) * mm_per_unit(bpy.context.scene) / 10.0
    return _map_knots(c, 0.0, length), far


def update_fit_build(ob, spec):
    c, _dev = fit_from_curves(fit_sources(spec), spec["degree"], spec["spans"], tuple(spec.get("range", (0.0, 1.0))),
                              spec.get("fit_rule", ""), spec.get("fit_tol"))
    replace_curve(ob, c)
    if spec.get("edge"):                                # (the locators were measured when the surface moved, before the fit followed)
        from .curveman import _deviations
        from .diagnose import remeasure
        for o in list(_deviations(spec["surfaces"][0], ob.name)):
            remeasure(bpy.context, o)


def geometric_fit(pts, degree, spans, iterations=20):
    """Least-squares curve with fixed ends whose parameters are corrected toward the closest points (a geometric fit,
    for Duplicate Curve and Rebuild; Fit Curve uses Alias' own fitter, curvefit.py)."""
    k = [0.0] * (degree + 1) + [i / spans for i in range(1, spans)] + [1.0] * (degree + 1)
    return fit_points_on_knots(pts, degree, k, iterations)[0]


def fit_points_on_knots(pts, degree, k, iterations=20):
    """geometric_fit on a given clamped knot vector over [0, 1]. Returns (curve, parameters of the points)."""
    sc = _sc()
    P = np.asarray(pts, dtype=np.float64)
    k = [float(x) for x in k]
    # chord-length parameters to start; a point whose closest parameter jumps by more than a quarter of the
    # range (on a closed curve: to the other end of the seam) keeps its last one
    seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
    t_last = np.concatenate([[0.0], np.cumsum(seg)]) / (seg.sum() or 1.0)
    t = t_last
    c = None
    for it in range(iterations + 1):
        if c is not None:
            t = np.array([sc.curve_closest(c, tuple(p))[0] for p in P])
            t = np.where(np.abs(t - t_last) > 0.25, t_last, t)
            t[0], t[-1] = 0.0, 1.0
            t_last = t
        A = basis_matrix(k, degree, t)
        n = A.shape[1]
        Q = np.zeros((n, 3))
        Q[0], Q[-1] = P[0], P[-1]
        if n > 2:
            Q[1:-1] = np.linalg.lstsq(A[:, 1:-1], P - np.outer(A[:, 0], Q[0]) - np.outer(A[:, -1], Q[-1]), rcond=None)[0]
        c = (degree, list(k), [tuple(map(float, q)) for q in Q], None)
    return c, t


def curvature_fit(pts, degree, tol, knots, most):
    """Duplicate Curve > Curvature (Alias): starting from the knots of the plain duplicate, every span on which
    the curve is farther than tol from the points is halved, until all are within tol or the curve has `most`
    spans. Alias splits spans in two in the same way (2, 4 and 11 spans at 1, 0.01 and 0.001 mm on its test);
    where it places its first knots is not known, so its knots differ. Returns (curve, spans, deviation)."""
    sc = _sc()
    P = np.asarray(pts, dtype=np.float64)
    inner = sorted(set(float(x) for x in knots[degree + 1:len(knots) - degree - 1]))
    while True:
        k = [0.0] * (degree + 1) + inner + [1.0] * (degree + 1)
        c, _t = fit_points_on_knots(P, degree, k, 8)
        cl = [sc.curve_closest(c, tuple(q)) for q in P]
        d = np.array([np.linalg.norm(np.array(r[1]) - q) for r, q in zip(cl, P)])
        dev = float(d.max())
        edges = [0.0] + inner + [1.0]
        if dev <= tol or len(edges) - 1 >= most:
            return c, len(edges) - 1, dev
        bad = set()
        for r, e in zip(cl, d):
            if e > tol:
                bad.add(min(max(int(np.searchsorted(edges, r[0], side="right")) - 1, 0), len(edges) - 2))
        room = most - (len(edges) - 1)
        for i in sorted(bad)[:room]:
            inner.append(0.5 * (edges[i] + edges[i + 1]))
        inner.sort()


def _curvature_shape(form, m, theta):
    """Alias' G2 / G3 Curvature section in the oblique frame of the two tangent lines (corner 0, contacts (1, 0) and
    (0, 1)): m CVs after each contact on its tangent line (as surfcore::build::curvature_shape)."""
    fac = [1.0 + (form - 1.0) * i / m for i in range(m + 1)]
    g = max(2.0 * math.sin(0.5 * theta), 1e-9)
    a = 1.0 / (sum(fac[:m]) + fac[m] / g)
    xs, acc = [], 0.0
    for f in fac[:m]:
        acc += f * a
        xs.append(acc)
    return [(1.0, 0.0)] + [(1.0 - x, 0.0) for x in xs] + [(0.0, 1.0 - x) for x in reversed(xs)] + [(0.0, 1.0)]


def _match_jet(P, idx, d, order):
    """Move the CVs P[idx[2]] (and P[idx[3]] for order 3) of a Bezier so that at its end P[idx[0]] it has the
    curve's curvature (and curvature derivative): its derivatives those of the curve reparameterized
    (f1 = b1 d1, f2 = b1^2 d2 + b2 d1, f3 = b1^3 d3 + 3 b1 b2 d2 + b3 d1), b2 and b3 keeping the Bezier's own
    components along the tangent. d = the curve's (point, d1, d2, d3) at the contact."""
    n = len(P) - 1
    i0, i1, i2, i3 = idx
    d1, d2, d3 = (np.array(x, dtype=np.float64) for x in d[1:4])
    l1 = float(np.linalg.norm(d1))
    if l1 < 1e-300:
        return
    t = d1 / l1
    f1 = n * (P[i1] - P[i0])
    b1 = float(np.dot(f1, d1)) / (l1 * l1)
    f2 = n * (n - 1) * (P[i2] - 2 * P[i1] + P[i0])
    b2 = (float(np.dot(f2, t)) - b1 * b1 * float(np.dot(d2, t))) / l1
    f2 = b1 * b1 * d2 + b2 * d1
    P[i2] = f2 / (n * (n - 1)) + 2 * P[i1] - P[i0]
    if order < 3:
        return
    f3 = n * (n - 1) * (n - 2) * (P[i3] - 3 * P[i2] + 3 * P[i1] - P[i0])
    base = b1 ** 3 * d3 + 3 * b1 * b2 * d2
    b3 = (float(np.dot(f3, t)) - float(np.dot(base, t))) / l1
    P[i3] = (base + b3 * d1) / (n * (n - 1) * (n - 2)) + 3 * P[i2] - 3 * P[i1] + P[i0]


def curve_fillet_g2(a, b, r, nrm, form=1.0, match=(True, True), order=2, near=None):
    """Curve Fillet Section Type G2 Curvature (Alias 2027 help; Surfcore's construction, not compared in Alias): a
    degree 5 Bezier whose CVs are Surface Fillet's G2 section (`fillet_section_shape`, two CVs after each contact on
    its tangent line, Form Factor the arm ratio) between the contacts of a tangent circle, the second CV after each
    contact moved off the tangent line so the fillet takes that curve's curvature there; the circle is scaled until
    the fillet's radius of curvature in its middle is r (the Center Radius, as G1 Tangent). order 3 (G3 Curvature):
    degree 7, three CVs after each contact (Alias' G3 section of the Symmetric Fillet), the second and third moved so
    the fillet also takes the curve's curvature derivative (the reparameterized 3-jet).
    near: a point on each curve, see `fillet_near`.
    Returns (arc, parameter on a, parameter on b)."""
    sc = _sc()
    n = np.asarray(nrm, dtype=np.float64)
    n = n / (np.linalg.norm(n) or 1.0)

    def build(rc):
        _c, ua, ub = sc.curve_fillet(a, b, rc, tuple(n), True, near)
        da, db = sc.curve_eval(a, ua, 2), sc.curve_eval(b, ub, 2)
        pa, pb = np.array(da[0]), np.array(db[0])
        ta, tb = np.array(da[1]), np.array(db[1])
        # the corner: where the two tangent lines meet (in the plane)
        A = np.stack([ta, -tb], axis=1)
        st = np.linalg.lstsq(A, pb - pa, rcond=None)[0]
        c = pa + ta * st[0]
        e1, e2 = pa - c, pb - c
        if np.linalg.norm(e1) < 1e-12 or np.linalg.norm(e2) < 1e-12:
            raise ValueError("the curves' tangent lines meet at a contact point")
        cosang = float(np.dot(e1, e2) / (np.linalg.norm(e1) * np.linalg.norm(e2)))
        theta = float(np.arccos(np.clip(cosang, -1.0, 1.0)))
        if theta < 1e-3 or theta > np.pi - 1e-3:
            raise ValueError("the curves are parallel at the contacts")
        if order >= 3:
            P = [c + x * e1 + y * e2 for x, y in _curvature_shape(form, 3, theta)]
            deg = len(P) - 1
            da3, db3 = sc.curve_eval(a, ua, 3), sc.curve_eval(b, ub, 3)
            for idx, d, on in (((0, 1, 2, 3), da3, match[0]), ((deg, deg - 1, deg - 2, deg - 3), db3, match[1])):
                if on:                          # Curvature Side: the other side stays on its tangent line
                    _match_jet(P, idx, d, 3)
            arc = (deg, [0.0] * (deg + 1) + [1.0] * (deg + 1), [tuple(map(float, q)) for q in P], None)
            return arc, ua, ub
        P = [c + x * e1 + y * e2 for x, y in sc.fillet_section_shape("G2_CURVATURE", form, theta)]
        deg = len(P) - 1
        for i0, i1, i2, d, on in ((0, 1, 2, da, match[0]), (deg, deg - 1, deg - 2, db, match[1])):
            if not on:                          # Curvature Side: this side keeps its CVs on the tangent line
                continue
            d1, d2 = np.array(d[1]), np.array(d[2])
            sp = float(np.dot(d1, d1))
            if sp < 1e-300:
                continue
            kvec = (d2 - d1 * (np.dot(d1, d2) / sp)) / sp          # the curve's curvature vector there
            arm = float(np.linalg.norm(P[i1] - P[i0]))
            P[i2] = P[i2] + kvec * (deg / (deg - 1)) * arm * arm
        arc = (deg, [0.0] * (deg + 1) + [1.0] * (deg + 1), [tuple(map(float, q)) for q in P], None)
        return arc, ua, ub

    rc = r
    out = build(rc)
    for _ in range(8):
        dd = sc.curve_eval(out[0], 0.5, 2)
        d1, d2 = np.array(dd[1]), np.array(dd[2])
        k = float(np.linalg.norm(np.cross(d1, d2)) / np.linalg.norm(d1) ** 3)
        if not k > 0.0:
            break
        nxt = rc * r * k
        if abs(nxt - rc) <= 1e-12 * r:
            break
        rc = nxt
        out = build(rc)
    return out


def _tangent_offset(a, b, out):
    """Curve Fillet Specify Tangent Offset: the mean distance of the two contacts from the corner where the curves'
    tangent lines at the contacts meet (closest points of the two lines)."""
    sc = _sc()
    _arc, ua, ub = out
    da, db = sc.curve_eval(a, ua, 1), sc.curve_eval(b, ub, 1)
    pa, pb, ta, tb = (np.array(x, dtype=np.float64) for x in (da[0], db[0], da[1], db[1]))
    st = np.linalg.lstsq(np.stack([ta, -tb], axis=1), pb - pa, rcond=None)[0]
    ca, cb = pa + ta * st[0], pb + tb * st[1]
    return 0.5 * (float(np.linalg.norm(ca - pa)) + float(np.linalg.norm(cb - pb)))


def fillet_near(cs, crvs):
    """The point of each curve its fillet should start from: where it was picked, else half way along it. Two curves
    that cross have a fillet in each of the four corners (and at each crossing): the one with its contacts nearest to
    these points is built, on the picked parts of the curves."""
    from .surftools import _pick_where
    out = []
    for o, c in zip(cs, crvs):
        w = _pick_where.get(o.name)
        if w is None:
            P = np.asarray(_sc().curve_polyline(c, 16), dtype=np.float64)
            L = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
            w = [float(np.interp(0.5 * L[-1], L, P[:, i])) for i in range(3)]
        out.append(tuple(map(float, w)))
    return tuple(out)


def trim_to_fillet(a, b, ua, ub, nrm):
    """Curve Fillet's Trim: each curve cut at its contact, the part towards the corner removed. The corner is the crossing
    nearest to the contacts (seen along the plane's normal), where the curves do not cross their closest points. A closed
    curve loses only its part between the contact and the corner. Returns for each curve (the part that stays, which of its
    ends is the contact (0 / 1), the part that goes), or None: not cut."""
    sc = _sc()
    pa, pb = (np.array(sc.curve_eval(c, u, 0)[0]) for c, u in ((a, ua), (b, ub)))
    hits = curve_curve_hits(a, b, nrm, both=True)
    if hits:
        far = lambda h: (np.linalg.norm(np.array(sc.curve_eval(a, float(h[0]), 0)[0]) - pa)
                         + np.linalg.norm(np.array(sc.curve_eval(b, float(h[1]), 0)[0]) - pb))
        corner = [_norm_param(c, float(u)) for c, u in zip((a, b), min(hits, key=far))]
    else:
        corner = closest_between(a, b)[:2]
    out = []
    for c, u, tc in ((a, ua, corner[0]), (b, ub, corner[1])):
        t = _norm_param(c, u)
        size = float(np.ptp(np.array(c[2]), axis=0).max())
        ends = [np.array(sc.curve_eval(c, e, 0)[0]) for e in _domain(c)]
        if np.linalg.norm(ends[0] - ends[1]) < 1e-9 * size:
            k0, k1 = _domain(c)
            if _is_periodic(c):
                c = detach_periodic(c, k0 + tc * (k1 - k0))
            elif 1e-6 < tc < 1 - 1e-6:
                p0, p1 = sc.curve_split(c, tc)
                c = sc.curve_join(p1, p0)[0]
            t = _norm_param(c, sc.curve_closest(c, tuple(map(float, pa if not out else pb)))[0])
            tc = 0.0 if t < 0.5 else 1.0           # (it starts and ends at the corner now: the near part goes)
        if 1e-4 < t < 1 - 1e-4:
            p0, p1 = sc.curve_split(c, t)
            out.append((p0, 1, p1) if tc > t else (p1, 0, p0))       # keep the piece away from the corner
        else:
            out.append(None)
    return out


def fillet_curve(a, b, opts, nrm, near):
    """Curve Fillet between the curves a and b with the tool's options (a dict: an operator's or a history's).
    Returns (fillet, parameter of the contact on a, on b). Rule "ALIAS2027": Alias' sections (curvefillet.py); histories without it
    keep Surfcore's first construction."""
    if opts.get("rule") == "ALIAS2027":
        from .curvefillet import fillet
        return fillet(a, b, opts, nrm, near)
    sec = opts["section"]

    def build(r):
        if sec in ("G2", "G3"):
            return curve_fillet_g2(a, b, r, nrm, opts["form"], (opts["curvature_side"] != "SIDE2", opts["curvature_side"] != "SIDE1"),
                                   3 if sec == "G3" else 2, near)
        return _sc().curve_fillet(a, b, r, nrm, sec != "TANGENT", near)
    if opts["construction"] == "CHORD":          # the radius scaled until the contacts are Chord Length apart
        r = chord = opts["chord"]
        out = build(r)
        for _ in range(30):
            got = (_tangent_offset(a, b, out) if opts["specify"] == "TANGENT_OFFSET" else
                   float(np.linalg.norm(np.array(out[0][2][0]) - np.array(out[0][2][-1]))))
            if got < 1e-12 or abs(got - chord) <= 1e-9 * chord:
                break
            r *= chord / got
            out = build(r)
    else:
        out = build(opts["radius"])
    arc, ua, ub = out
    if sec == "CHAMFER":
        arc = (1, [0.0, 0.0, 1.0, 1.0], [tuple(arc[2][0]), tuple(arc[2][-1])], None)
    return arc, ua, ub


# ---- Curve Fillet's history. With Trim the picked curves themselves are cut, so the fillet keeps each one's shape from
# before it ("retrim", as fillets keep the trims of their surfaces; "retrim_at": the order of the cuts) and a curve its
# shape after the last cut (CUT_KEY). An update starts from the uncut shapes. A curve whose shape is not the one after
# the cut was edited since: its uncut shape is then the edited one carried on past the contact by the length that went
# ("cut_ends"). A curve cut by several fillets is written once, by the last of them.

CUT_KEY = "sc_cut_curve"


def curve_state(ob):
    from .curves import curve_tuple
    deg, knots, pts, _w = curve_tuple(ob)
    return {"degree": deg, "knots": [float(x) for x in knots], "cv": [float(c) for p in pts for c in p]}


def _state_curve(st):
    cv = st["cv"]
    return (st["degree"], list(st["knots"]), [tuple(cv[i:i + 3]) for i in range(0, len(cv), 3)], None)


def _local_state(ob, crv_world):
    from . import to_local
    from .curves import polynomial
    deg, knots, pts, _w = polynomial(crv_world)
    return {"degree": deg, "knots": [float(x) for x in knots], "cv": [float(c) for p in to_local(ob, pts) for c in p]}


def _state_world(ob, st):
    from . import to_world
    deg, knots, pts, _w = _state_curve(st)
    return deg, knots, to_world(ob, pts), None


def same_state(a, b):
    if a["degree"] != b["degree"] or len(a["knots"]) != len(b["knots"]) or len(a["cv"]) != len(b["cv"]):
        return False
    size = max(max(map(abs, a["cv"])), 1e-300)
    return (max(abs(x - y) for x, y in zip(a["cv"], b["cv"])) <= 1e-9 * size
            and max(abs(x - y) for x, y in zip(a["knots"], b["knots"])) <= 1e-9 * max(abs(a["knots"][-1] - a["knots"][0]), 1e-300))


def put_state(ob, st, cut=False):
    """Give a curve this shape (local), if it has another one (writing the same again would be a change that its history
    follows, without end). cut: what a fillet left of it."""
    from .curves import rebuild_display, write_curve
    if ob.mode != 'EDIT':
        if curve_state(ob) != st:
            write_curve(ob, _state_curve(st))
            rebuild_display(ob)
        if cut:
            ob[CUT_KEY] = json.dumps(st)


def _cutters(name):
    """The fillets that trimmed the curve `name`: [(when, the end they cut and the length that went)], the first one first."""
    from .surftools import BUILD_KEY
    out = {}                                     # (by time: a copy of a fillet is no second cut)
    for o in bpy.data.objects:
        if BUILD_KEY in o and '"CURVEFILLET"' in o[BUILD_KEY]:
            sp = json.loads(o[BUILD_KEY])
            if sp.get("tool") == "CURVEFILLET" and name in (sp.get("retrim") or {}):
                out[sp["retrim_at"]] = sp["cut_ends"].get(name)
    return sorted(out.items())


def _uncut(ob, st, at, frac):
    """A trimmed curve's shape before the cut `at` (local) and the place of the pick on it. st: the one kept then, which
    holds unless the curve was edited since."""
    now, last = curve_state(ob), json.loads(ob[CUT_KEY]) if CUT_KEY in ob else None
    if last is None or same_state(now, last):
        return st, frac
    sc = _sc()
    old, was, crv = _state_curve(st), _state_curve(last), _state_curve(now)
    P, Q = np.array(crv[2]), np.array(was[2])
    turned = (np.linalg.norm(P[0] - Q[-1]) + np.linalg.norm(P[-1] - Q[0])
              < np.linalg.norm(P[0] - Q[0]) + np.linalg.norm(P[-1] - Q[-1]))        # (Reverse: its ends changed places)
    f = _norm_param(was, sc.curve_closest(was, tuple(sc.curve_eval(old, _at(old, frac), 0)[0]))[0])
    p = sc.curve_eval(crv, _at(crv, 1.0 - f if turned else f), 0)[0]
    for when, cut in reversed(_cutters(ob.name)):
        if cut and when >= at:
            crv = sc.curve_extend(crv, bool(cut[0]) != bool(turned), cut[1])
    return ({"degree": crv[0], "knots": [float(x) for x in crv[1]], "cv": [float(c) for q in crv[2] for c in q]},
            float(_norm_param(crv, sc.curve_closest(crv, tuple(p))[0])))


def _at(crv, frac):
    lo, hi = _domain(crv)
    return lo + frac * (hi - lo)


def update_fillet_build(ob, spec, cuts):
    """History of Curve Fillet: the fillet again and, with Trim, the curves cut again (cuts: {curve: [(when, shape)]}, what
    was rebuilt or cut earlier in this update)."""
    from types import SimpleNamespace
    from . import REPORT_KEY
    from .surftools import BUILD_KEY
    cs = [object_named(n) for n in spec["curves"]]
    if any(c is None for c in cs):
        raise ValueError("an input curve is missing")
    rt, at = spec.get("retrim"), spec.get("retrim_at")
    base, given, last = [], {}, {}
    for i, c in enumerate(cs):
        if not rt:
            base.append(world(c))
            continue
        before = [x for x in cuts.get(c.name, ()) if x[0] < at]
        if before:
            st = given[c.name] = max(before, key=lambda x: x[0])[1]
        else:
            st, spec["near"][i] = _uncut(c, rt[c.name], at, spec["near"][i])
        rt[c.name] = st
        last[c.name] = _cutters(c.name)[-1][0] <= at
        base.append(_state_world(c, st))
    a, b = base
    nrm = _plane_normal((1, [], list(a[2]) + list(b[2]), None), bpy.context, SimpleNamespace(sc_view=tuple(spec["view"])))
    near = tuple(tuple(map(float, _sc().curve_eval(q, _at(q, f), 0)[0])) for q, f in zip(base, spec["near"]))
    try:
        arc, ua, ub = fillet_curve(a, b, spec, nrm, near)
    except ValueError:
        for c in cs:                             # no fillet: the curve as it came to this tool, not cut here
            if c.name in given:
                spec["cut_ends"][c.name] = None
                if last[c.name]:
                    put_state(c, given[c.name], cut=True)
        if given:
            ob[BUILD_KEY] = json.dumps(spec)
        raise
    if "piece" in spec:                          # (Keep Original: a curve's part up to the fillet)
        i = spec["piece"]
        got = trim_to_fillet(a, b, ua, ub, nrm)[i]
        arc = base[i] if got is None else got[0]
    put_state(ob, _local_state(ob, arc))
    if rt and all(c.mode != 'EDIT' for c in cs):
        cut_curves(cs, spec, trim_to_fillet(a, b, ua, ub, nrm), cuts, last)
        ob[BUILD_KEY] = json.dumps(spec)
    if str(ob.get(REPORT_KEY, "")).startswith("History: "):
        del ob[REPORT_KEY]


def cut_curves(cs, spec, pieces, cuts, last):
    """The trimmed curves written, and into the history which end went by how much."""
    for c, got in zip(cs, pieces):
        st, end = spec["retrim"][c.name], None
        if got is not None:
            st = _local_state(c, got[0])
            end = [got[1], _length(_state_curve(_local_state(c, got[2])))]
        spec["cut_ends"][c.name] = end
        cuts.setdefault(c.name, []).append((spec["retrim_at"], st))
        if last[c.name]:
            put_state(c, st, cut=True)


class SURFCORE_OT_curve_fillet(_Edit, bpy.types.Operator):
    """Curve Fillet: a fillet between two picked curves (optionally trimming them) with Alias' section types; degree 5, one span,
    set by the radius of curvature in its middle, by its contacts, or by both"""
    bl_idname = "surfcore.curve_fillet"
    bl_label = "Fillet Curves"
    need = 2
    section: EnumProperty(name="Section Type", items=[
        ("CHAMFER", "G0 Chamfer", "A straight line between the contacts of the circle of the Tangent Offset"),
        ("CIRCULAR", "G1 Circular", "Alias' circular section on the circle of the Tangent Offset (as Surface Fillet's)"),
        ("TANGENT", "G1 Tangent", "Tangent to both curves (Alias' default)"),
        ("G2", "G2 Curvature", "Curvature continuous with both curves"),
        ("G3", "G3 Curvature", "Also the change of curvature continuous with both curves, degree 7"),
        ("ARC", "G2 Curvature/Arc", "Curvature continuous with both curves, an arc in the middle")], default="TANGENT")
    construction: EnumProperty(name="Construction Type", items=[
        ("RADIUS", "Radius", "The fillet is set by its radius (Alias' default)"),
        ("CHORD", "Chord", "The fillet is set by the distance between its contacts")], default="RADIUS")
    size: EnumProperty(name="Specify", items=[
        ("OFFSET", "Tangent Offset", "The radius of the ball that touches both curves at the contacts"),
        ("CENTER", "Center Radius", "The fillet's smallest radius of curvature (Alias' default)"),
        ("BOTH", "Both", "Both lengths are given, the Form Factor follows from them")], default="CENTER")
    radius: FloatProperty(name="Center Radius", default=0.005, min=1e-6, unit='LENGTH',
                          description="The fillet's smallest radius of curvature (Alias' default 5 mm)")
    offset: FloatProperty(name="Tangent Offset", default=0.01, min=1e-6, unit='LENGTH',
                          description="The radius of the ball that touches both curves at the contacts; G0 Chamfer and G1 Circular "
                                      "always take this one (Alias' default 10 mm)")
    specify: EnumProperty(name="Chordal Type", items=[
        ("CHORDAL", "Chordal Length", "The straight distance between the contacts (Alias' default)"),
        ("TANGENT_OFFSET", "Tangent Length", "The distance from the corner where the tangent lines at the contacts "
                                             "meet to each contact (the mean of the two)")], default="CHORDAL")
    chord: FloatProperty(name="Chord Length", default=0.01, min=1e-6, unit='LENGTH',
                         description="Construction Type Chord: the length that Chordal Type names (Alias' default 10 mm)")
    form: FloatProperty(name="Form Factor", default=1.0, min=0.1, max=2.0,
                        description="The ratio of the inner to the outer CV arms: small values draw the fillet into the corner "
                                    "(Alias' default 1.0)")
    arc_range: FloatProperty(name="Arc Range", default=1.0, min=0.0, max=1.0,
                             description="G2 Curvature/Arc: how much of the section is the arc (Alias' default 1.0)")
    curvature_side: EnumProperty(name="Curvature Side", items=[
        ("BOTH", "Both", "The curvature of both curves is taken (Alias' default)"),
        ("SIDE1", "Side 1", "Only the first curve's curvature"),
        ("SIDE2", "Side 2", "Only the second curve's curvature")], default="BOTH")
    explicit: BoolProperty(name="Explicit Control", default=False, description="Set the fillet's degree (Alias: off)")
    degree: IntProperty(name="Degree", default=5, min=1, max=7,
                        description="The fillet's degree: G1 3 to 6, G2 Curvature 5 to 7, G0 Chamfer any; the nearest one the "
                                    "section has is taken (Alias' default 5)")
    trim: BoolProperty(name="Trim", default=False)        # Alias: originals are not trimmed
    keep_original: BoolProperty(name="Keep Original", default=False,
                                description="Trim: the two curves stay as they are, new curves are made of the parts that are kept")
    history: BoolProperty(name="Create History", default=True,
                          description="The fillet follows when one of the two curves changes (Alias default); with Trim the "
                                      "curves are trimmed again")
    space_rule: StringProperty(default="ALIAS2027", options={'HIDDEN', 'SKIP_SAVE'})        # (curves in space; "": v0.486.0 and older)
    META_KEEP = ("space_rule",)
    sc_view: VIEW_PROP

    OPTIONS = ("section", "form", "curvature_side", "construction", "chord", "specify", "radius", "size", "offset", "arc_range")
    DEGREES = {"TANGENT": (3, 6), "CIRCULAR": (3, 6), "G2": (5, 7), "CHAMFER": (1, 7)}

    def draw(self, context):
        col = self.layout.column()
        col.use_property_split = True
        col.use_property_decorate = False
        sec, chord = self.section, self.construction == "CHORD"
        own = sec not in ("CHAMFER", "CIRCULAR")
        rows = ["construction", "section"]
        rows += ["specify", "chord"] if chord else (["size"] if own else [])
        if not chord:
            rows += [n for n, on in (("radius", own and self.size != "OFFSET"), ("offset", not own or self.size != "CENTER")) if on]
        if own and (chord or self.size != "BOTH"):
            rows.append("form")
        rows += {"ARC": ["arc_range"], "G2": ["curvature_side"], "G3": ["curvature_side"]}.get(sec, [])
        if sec in self.DEGREES:
            rows += ["explicit"] + (["degree"] if self.explicit else [])
        for n in rows + ["trim"] + (["keep_original"] if self.trim else []) + ["history"]:
            col.prop(self, n)

    def execute(self, context):
        cs = self.curves(context)
        if not cs:
            return {'CANCELLED'}
        cs = cs[:2]
        a, b = world(cs[0]), world(cs[1])
        nrm = _plane_normal((1, [], list(a[2]) + list(b[2]), None), context, self)
        near = fillet_near(cs, (a, b))
        opts = {"rule": "ALIAS2027", **({"space": "ALIAS2027"} if self.space_rule else {}), **{k: getattr(self, k) for k in self.OPTIONS}}
        lo, hi = self.DEGREES.get(self.section, (5, 5))
        opts["degree"] = min(max(self.degree, lo), hi) if self.explicit else 5
        try:
            arc, ua, ub = fillet_curve(a, b, opts, nrm, near)
        except ValueError as e:
            self.report({'WARNING'}, str(e))
            return {'CANCELLED'}
        made = [new_curve(context, "fillet", arc, cs[0])]
        keep = self.trim and self.keep_original
        pieces = trim_to_fillet(a, b, ua, ub, nrm) if self.trim else [None, None]
        if keep:                                         # (Alias' Keep Original; a curve that ends at its contact: all of it)
            made += [new_curve(context, "trim_curve", q if got is None else got[0], o) for o, q, got in zip(cs, (a, b), pieces)]
        history = self.history
        if history and self.trim and not keep and self._ring(cs):
            history = False
            self.report({'INFO'}, "Curve Fillet: no history: with Trim, a curve on surface or a curve built from the other "
                                  "one cannot be trimmed again")
        if history:
            from .surftools import BUILD_KEY, retrim_stamp
            spec = {"tool": "CURVEFILLET", "curves": [o.name for o in cs], "surfaces": [], **opts, "view": list(self.sc_view),
                    "near": [float(_norm_param(c, _sc().curve_closest(c, p)[0])) for c, p in zip((a, b), near)]}
            if keep:
                for i, o in enumerate(made[1:]):
                    o[BUILD_KEY] = json.dumps({**spec, "keep": True, "piece": i})
                spec["keep"] = True
            elif self.trim:
                spec.update(retrim={o.name: curve_state(o) for o in cs}, retrim_at=retrim_stamp(), cut_ends={})
                cut_curves(cs, spec, pieces, {}, {o.name: True for o in cs})
            made[0][BUILD_KEY] = json.dumps(spec)
        elif not keep:
            for o, got in zip(cs, pieces):
                if got is not None:
                    replace_curve(o, got[0])
        _select(context, made[:1])
        return {'FINISHED'}

    @staticmethod
    def _ring(cs):
        """Would cutting these curves again change what one of them is made from?"""
        from .surftools import history_plan
        names = [o.name for o in cs]
        return any(COS_KEY_ in o for o in cs) or any(set(history_plan([n])) & set(names) for n in names)


class SURFCORE_OT_curve_trim(_Edit, bpy.types.Operator):
    """Curve & COS Trim (Alias): cut the picked curves where the Ctrl-picked curves or surfaces cross
    them (without Ctrl picks: the first picked curve by the others) and keep the part where each
    was picked (Segment: keep all the pieces)"""
    bl_idname = "surfcore.curve_trim"
    bl_label = "Curve & COS Trim"
    need = 2
    trim_type: EnumProperty(name="Trim Type", items=[
        ("GEOMETRY", "Geometry", "Trim at the crossings with other curves, surfaces or the construction plane"),
        ("RANGE", "Range", "Trim one curve to the range between Start and End")], default="GEOMETRY")
    range_start: FloatProperty(name="Start", default=0.0, min=0.0, max=1.0, precision=4,
                               description="Range: where the kept part starts, as a fraction of the curve's "
                                           "parameter range (Alias' start manipulator)")
    range_end: FloatProperty(name="End", default=1.0, min=0.0, max=1.0, precision=4,
                             description="Range: where the kept part ends, as a fraction of the curve's parameter "
                                         "range (Alias' end manipulator)")
    segment: BoolProperty(name="Segment", default=False,
                          description="Split at the crossings (Range: at Start and End) and keep all pieces")
    project: BoolProperty(name="Project", default=False,
                          description="Geometry: the cutting curves are projected onto the curve along the Vector "
                                      "(crossings as seen along it, in any view)")
    vector: EnumProperty(name="Vector", items=[
        ("X", "X", "Project along X"), ("Y", "Y", "Project along Y"), ("Z", "Z", "Project along Z"),
        ("VIEW", "View", "Along the view direction when the tool ran (Alias default)"),
        ("PICKED", "Picked", "Along the Picked Vector (a construction vector)")], default="VIEW")
    picked_vector: StringProperty(name="Picked Vector",
                                  description="Name of a construction vector (Trim Surface's Retain Vector makes one)")
    keep_originals: BoolProperty(name="Keep Originals", default=True,
                                 description="Keep the old curve; the result is new (Alias default)")
    display_original: EnumProperty(name="Display Original", items=[
        ("VISIBLE", "Visible", "The original curves stay visible"),
        ("INVISIBLE", "Invisible", "The original curves are hidden"),
        ("TEMPLATE", "Template", "The original curves are templated")], default="VISIBLE")
    exact: BoolProperty(name="Exact 3D intersections", default=False,
                        description="Curves must meet in 3D (perspective views); off: crossings as seen in the "
                                    "view (orthographic views)")
    history: BoolProperty(name="Create History", default=True,
                          description="The trimmed curve follows when the curve or the cutters change (Alias default; "
                                      "one kept piece with Keep Originals on)")
    create_vector: BoolProperty(name="Create Vector", default=False,
                                description="Project: also keep the projection vector as a construction vector (at "
                                            "the 3D cursor; Alias' Retain / Create Vector), usable later as Picked")
    cutters: StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'},
                            description="JSON list of the cutting objects' names (Ctrl+click picks, as Alias); "
                                        "empty: the first picked curve is trimmed by the others")
    keeps: StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'},
                          description="JSON {curve name: [world points]}: extra keep indicators (Shift+click on a "
                                      "picked curve, as Alias); each keeps the piece it lies on")
    sc_view: VIEW_PROP

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "trim_type")
        if self.trim_type == "RANGE":
            col = lay.column(align=True)
            col.prop(self, "range_start")
            col.prop(self, "range_end")
        lay.prop(self, "segment")
        if self.trim_type == "GEOMETRY":
            lay.prop(self, "project")
            if self.project:
                lay.prop(self, "vector")
                if self.vector == "PICKED":
                    lay.prop_search(self, "picked_vector", context.scene, "objects")
                else:
                    lay.prop(self, "create_vector")
            else:
                lay.prop(self, "exact")
        lay.prop(self, "keep_originals")
        if self.keep_originals:
            lay.prop(self, "display_original")
        lay.prop(self, "history")

    def _vector(self, context):
        """The projection vector of Project (None: off)."""
        if not self.project:
            return None
        if self.vector in ("X", "Y", "Z"):
            return tuple(1.0 if a == self.vector else 0.0 for a in "XYZ")
        if self.vector == "PICKED":
            ob = object_named(self.picked_vector)
            if ob is None or ob.get("sc_construction") != "VECTOR":
                raise ValueError("Project: Picked needs the name of a construction vector")
            return tuple(map(float, ob.matrix_world.col[2][:3]))
        return view_axis(self, context)

    def _show_original(self, o):
        if not self.keep_originals or COS_KEY_ in o:     # Alias: not for curves on surface
            return
        from . import hide_object
        from .picking import set_template
        if self.display_original == "INVISIBLE":
            hide_object(o)
            o.select_set(False)
        elif self.display_original == "TEMPLATE":
            set_template(o, True)
            o.select_set(False)

    def _range(self, context, o):
        """Trim Type Range: the piece of one curve between Start and End (Segment: the curve cut there)."""
        import json
        from .surftools import BUILD_KEY
        a, b = sorted((self.range_start, self.range_end))
        if b - a < 1e-6:
            self.report({'INFO'}, "Curve & COS Trim: Start and End are equal")
            return {'CANCELLED'}
        A = world(o)
        lo, hi = _domain(A)
        cuts = [lo + t * (hi - lo) for t in (a, b) if 1e-9 < t < 1 - 1e-9]
        pieces = split_many(A, cuts) if cuts else [A]
        bounds = [lo] + cuts + [hi]
        ranges = list(zip(bounds, bounds[1:]))
        if not self.segment:
            k = _piece_at(ranges, lo + 0.5 * (a + b) * (hi - lo))
            pieces, ranges = [pieces[k]], [ranges[k]]
        made = []
        pieces = [_map_knots(pc, *rg) for pc, rg in zip(pieces, ranges)]     # Alias: the original parameters
        for i, (pc, rg) in enumerate(zip(pieces, ranges)):
            if i == 0 and not self.keep_originals:
                replace_curve(o, pc)
                ob = o
            else:
                ob = new_curve(context, "trim_curve", pc, o)
            set_piece_cos(ob, o, rg)
            made.append(ob)
        history = self.history and not self.segment and self.keep_originals
        if history:
            made[0][BUILD_KEY] = json.dumps({"tool": "TRIM", "curves": [o.name], "surfaces": [], "source": o.name,
                                             "cutters": [], "range": [a, b]})
        self._show_original(o)
        _select(context, made)
        if history:                              # Alias: arrow manipulators at both ends of the kept part
            from .meshman import made as start_manipulators
            start_manipulators(self, made[0])
        self.report({'INFO'}, f"Curve & COS Trim (Range {a:.4g} .. {b:.4g}): {len(made)} curve(s)")
        return {'FINISHED'}

    def execute(self, context):
        import json
        from . import is_surface
        from .curves import is_sc_curve
        from .surftools import BUILD_KEY, _pick_order, _pick_where
        sel = [o for o in context.selected_objects if not o.get("sc_display") and (is_sc_curve(o) or is_surface(o))]
        order = {n: i for i, n in enumerate(_pick_order)}
        sel.sort(key=lambda o: order.get(o.name, -1))
        if self.trim_type == "RANGE":
            if not sel or not is_sc_curve(sel[0]):
                self.report({'INFO'}, "Curve & COS Trim (Range): pick one curve")
                return {'CANCELLED'}
            return self._range(context, sel[0])
        from .evaluate import cplane
        from .prompts import ctrl_picked
        if not self.cutters and any(o.name in ctrl_picked for o in sel):
            self.cutters = json.dumps([o.name for o in sel if o.name in ctrl_picked])
        ctrl_picked.clear()                     # used once; a re-run keeps self.cutters
        if self.cutters:        # Alias: curves picked with a plain click are trimmed, Ctrl-picked objects cut
            names = set(json.loads(self.cutters))
            cutters = [o for o in sel if o.name in names]
            targets = [o for o in sel if o.name not in names and is_sc_curve(o)]
        else:                   # the first picked curve, cut by the other picks
            targets, cutters = sel[:1], sel[1:]
        plane = cplane(context.scene) if not cutters else None
        if not targets or not is_sc_curve(targets[0]) or (not cutters and plane is None):
            self.report({'INFO'}, "Curve & COS Trim: pick the curves to trim, then Ctrl+click the curves or surfaces "
                                  "that cut them (or set a construction plane)")
            return {'CANCELLED'}
        if len({COS_KEY_ in o for o in targets}) > 1:
            self.report({'INFO'}, "Curve & COS Trim: curves and curves on surface cannot be trimmed together "
                                  "(as Alias)")
            return {'CANCELLED'}
        rv3d = getattr(context, "region_data", None)
        if not any(tuple(self.sc_view)) and rv3d is not None:
            self.exact = bool(rv3d.is_perspective)
        try:
            vec = self._vector(context)
        except ValueError as e:
            self.report({'WARNING'}, str(e))
            return {'CANCELLED'}
        view = view_axis(self, context)
        if vec is not None:                     # Project: the cutters seen along the vector, whatever the view
            view, exact = vec, False
            if self.create_vector and self.vector != "PICKED":
                from .trimtool import construction_vector
                cv = construction_vector(context, vec)
                self.report({'INFO'}, f"Curve & COS Trim: construction vector {cv.name} kept")
        else:
            exact = self.exact
        tol = max(float(getattr(context.scene, "surfcore_tol_position", 1e-5)), 1e-9)
        plane = None if plane is None else [list(map(float, plane[0])), list(map(float, plane[1]))]
        made, crossings, missed, several = [], 0, [], 0
        from .surftools import _keep_extra
        if not self.keeps and _keep_extra:
            self.keeps = json.dumps({n: [list(map(float, q)) for q in v] for n, v in _keep_extra.items() if v})
        _keep_extra.clear()                     # used once; a re-run keeps self.keeps
        extra = json.loads(self.keeps) if self.keeps else {}
        history = self.history and not self.segment and self.keep_originals
        for o in targets:
            us, pieces, ranges = trim_pieces(o, cutters, None if exact else view, tol, plane)
            if not us:
                missed.append(o.name)
                continue
            crossings += len(us)
            keep_param = None
            if not self.segment:
                sc = _sc()
                where = _pick_where.get(o.name)
                if where is not None:
                    keep_param = float(sc.curve_closest(world(o), tuple(where))[0])
                    k = _piece_at(ranges, keep_param)
                else:
                    k = max(range(len(pieces)), key=lambda i: _length(pieces[i]))
                    keep_param = 0.5 * (ranges[k][0] + ranges[k][1])
                ks = [k]                # Alias: Shift+click drops more keep indicators, each keeps its piece
                for q in extra.get(o.name, []):
                    kq = _piece_at(ranges, float(sc.curve_closest(world(o), tuple(q))[0]))
                    if kq not in ks:
                        ks.append(kq)
                if len(ks) > 1:
                    several += 1
                pieces, ranges = [pieces[i] for i in ks], [ranges[i] for i in ks]
            mine = []
            # Alias 2027.1 (alias_check/CURVE_TRIM_2027.md): each piece keeps the original parameters (u0 .. u1 of
            # the source), unlike Curve Section's pieces, which start at 0
            pieces = [_map_knots(pc, *rg) for pc, rg in zip(pieces, ranges)]
            for i, (pc, rg) in enumerate(zip(pieces, ranges)):
                if i == 0 and not self.keep_originals:
                    replace_curve(o, pc)
                    ob = o
                else:
                    ob = new_curve(context, "trim_curve", pc, o)      # Alias' name for a trimmed copy
                set_piece_cos(ob, o, rg)
                mine.append(ob)
            if history and len(mine) == 1:
                mine[0][BUILD_KEY] = json.dumps({
                    "tool": "TRIM", "curves": [o.name] + [c.name for c in cutters if is_sc_curve(c)],
                    "surfaces": [c.name for c in cutters if is_surface(c)], "source": o.name,
                    "cutters": [c.name for c in cutters], "keep_param": keep_param, "plane": plane,
                    "view": None if exact else list(view), "tol": tol})
            self._show_original(o)
            made += mine
        if not made:
            self.report({'INFO'}, "Curve & COS Trim: the curves do not cross")
            return {'CANCELLED'}
        _select(context, made)
        cos = " (curve on surface)" if COS_KEY_ in targets[0] else ""
        miss = f"; not crossed: {', '.join(missed)}" if missed else ""
        self.report({'INFO'}, f"Curve & COS Trim: {len(targets) - len(missed)} curve(s) trimmed, {crossings} "
                              f"crossing(s), {len(made)} result(s){cos}{miss}"
                              + ("" if history or not self.history else
                                 "; no history for Segment or with Keep Originals off")
                              + (f"; {several} curve(s) kept in several pieces (no history)" if several else ""))
        return {'FINISHED'}


COS_KEY_ = "sc_cos"


def _piece_at(ranges, u):
    """Index of the piece whose parameter range holds u (the nearest one otherwise)."""
    for i, (a, b) in enumerate(ranges):
        if a - 1e-12 <= u <= b + 1e-12:
            return i
    return min(range(len(ranges)), key=lambda i: min(abs(u - ranges[i][0]), abs(u - ranges[i][1])))


def trim_pieces(src, cutters, view, tol, plane=None):
    """Crossings of the curve `src` with the cutter curves / surfaces (or the construction plane
    (origin, normal)), its pieces and each piece's parameter range on `src`. A trimmed surface cuts
    only inside its trim; a curve's own surface (curve on surface) does not cut it."""
    import json
    from . import is_surface, surface_tuple
    A = world(src)
    own = json.loads(src[COS_KEY_]).get("surface") if COS_KEY_ in src else None
    us = []
    for c in cutters:
        if is_surface(c):
            if c.name == own:
                continue
            us += trimmed_surface_hits(A, c, tol)
        else:
            uvh = cos_cos_hits(src, c, A)
            us += uvh if uvh is not None else curve_curve_hits(A, world(c), view, tol)
    if plane is not None:
        us += curve_plane_hits(A, plane[0], plane[1])
    if not us:
        return [], [], []
    a, b = _domain(A)
    eps = 1e-9 * max(b - a, 1e-300)
    cuts = sorted(set(u for u in us if a + eps < u < b - eps))
    pieces = split_many(A, cuts)
    bounds = [a] + cuts + [b]
    if len(pieces) == len(bounds) - 1:
        ranges = list(zip(bounds, bounds[1:]))
    else:                                   # a cut was skipped: ranges from the pieces' ends
        sc = _sc()
        ranges = [(float(sc.curve_closest(A, tuple(sc.curve_eval(p, _domain(p)[0], 0)[0]))[0]),
                   float(sc.curve_closest(A, tuple(sc.curve_eval(p, _domain(p)[1], 0)[0]))[0])) for p in pieces]
    return us, pieces, ranges


def cos_cos_hits(src, cutter, A=None):
    """Two curves on the same surface cross where their (u, v) polylines cross (on the surface, whatever the
    view): the parameters on the source's 3D curve A there; None when they are not both on one surface."""
    import json
    if COS_KEY_ not in src or COS_KEY_ not in cutter:
        return None
    da, db = json.loads(src[COS_KEY_]), json.loads(cutter[COS_KEY_])
    if not da.get("surface") or da.get("surface") != db.get("surface"):
        return None
    s_ob = object_named(da["surface"])
    if s_ob is None:
        return None
    from . import surface_tuple
    sc = _sc()
    S = surface_tuple(s_ob, world=True)
    A = world(src) if A is None else A
    pa, pb = np.asarray(da["uv"], dtype=np.float64), np.asarray(db["uv"], dtype=np.float64)
    hits = []
    for i in range(len(pa) - 1):
        a0, r = pa[i], pa[i + 1] - pa[i]
        lo, hi = np.minimum(pa[i], pa[i + 1]), np.maximum(pa[i], pa[i + 1])
        for j in range(len(pb) - 1):
            b0, s = pb[j], pb[j + 1] - pb[j]
            if (np.maximum(pb[j], pb[j + 1]) < lo - 1e-12).any() or (np.minimum(pb[j], pb[j + 1]) > hi + 1e-12).any():
                continue
            den = r[0] * s[1] - r[1] * s[0]
            if abs(den) < 1e-300:
                continue
            w = b0 - a0
            ta = (w[0] * s[1] - w[1] * s[0]) / den
            tb = (w[0] * r[1] - w[1] * r[0]) / den
            if -1e-12 <= ta <= 1 + 1e-12 and -1e-12 <= tb <= 1 + 1e-12:
                hits.append(tuple(a0 + ta * r))
    out = []
    for uv in hits:
        p = sc.surface_eval(S, [uv])[0][0]
        u = float(sc.curve_closest(A, tuple(p))[0])
        if not any(abs(u - x) < 1e-9 for x in out):
            out.append(u)
    return out


def set_piece_cos(ob, src, rng):
    """A piece of a curve on surface stays a curve on surface: its (u, v) polyline is the source's,
    cut at the same parameters of the source curve (interpolated at the cuts)."""
    import json
    if COS_KEY_ not in src:
        if COS_KEY_ in ob and ob is not src:
            del ob[COS_KEY_]
        return
    d = json.loads(src[COS_KEY_])
    s_ob = object_named(d.get("surface", ""))
    if s_ob is None:
        return
    from . import surface_tuple
    sc = _sc()
    uv = np.asarray(d["uv"], dtype=np.float64)
    pts, _n = sc.surface_eval(surface_tuple(s_ob, world=True), [tuple(p) for p in uv])
    A = world(src)
    t = np.array([float(sc.curve_closest(A, tuple(p))[0]) for p in pts])
    if len(t) > 1 and t[-1] < t[0]:                 # polyline stored against the curve's direction
        uv, t = uv[::-1], t[::-1]
    t = np.maximum.accumulate(t)
    lo, hi = rng

    def at(u):
        k = int(np.clip(np.searchsorted(t, u), 1, len(t) - 1))
        f = 0.0 if t[k] <= t[k - 1] else (u - t[k - 1]) / (t[k] - t[k - 1])
        return tuple(uv[k - 1] + min(max(f, 0.0), 1.0) * (uv[k] - uv[k - 1]))
    inner = [tuple(p) for p, u in zip(uv, t) if lo < u < hi]
    new = [at(lo)] + inner + [at(hi)]
    ob[COS_KEY_] = json.dumps({"surface": s_ob.name, "uv": [list(map(float, p)) for p in new]})


def update_trim_build(ob, spec):
    """History of Curve & COS Trim: trim the source again with the cutters; keep the piece that holds
    the remembered position along the source."""
    src = object_named(spec["source"])
    cutters = [object_named(n) for n in spec["cutters"]]
    if src is None or any(c is None for c in cutters):
        raise ValueError("an input of the trim is missing")
    if "range" in spec:                         # Trim Type Range: the same fractions of the parameter range
        A = world(src)
        lo, hi = _domain(A)
        a, b = spec["range"]
        cuts = [lo + t * (hi - lo) for t in (a, b) if 1e-9 < t < 1 - 1e-9]
        pieces = split_many(A, cuts) if cuts else [A]
        bounds = [lo] + cuts + [hi]
        ranges = list(zip(bounds, bounds[1:]))
        k = _piece_at(ranges, lo + 0.5 * (a + b) * (hi - lo))
        replace_curve(ob, _map_knots(pieces[k], *ranges[k]))
        set_piece_cos(ob, src, ranges[k])
        return
    _us, pieces, ranges = trim_pieces(src, cutters, spec.get("view"), spec.get("tol", 1e-5), spec.get("plane"))
    if not pieces:
        raise ValueError("the curves no longer cross")
    k = _piece_at(ranges, spec["keep_param"])
    replace_curve(ob, _map_knots(pieces[k], *ranges[k]))
    set_piece_cos(ob, src, ranges[k])


def insert_knot(crv, u):
    """One knot at the curve's own parameter u (Boehm), the other knots and the parameter range kept, as Alias'
    Insert (alias_check/INSERT_2027.md); weights are carried as homogeneous coordinates."""
    deg, k, P, w = crv
    k = [float(x) for x in k]
    a, b = k[deg], k[-deg - 1]
    if not a < u < b:
        raise ValueError("the parameter lies outside the curve")
    H = np.asarray(P, dtype=np.float64)
    W = np.ones(len(H)) if w is None else np.asarray(w, dtype=np.float64)
    H = np.hstack([H * W[:, None], W[:, None]])
    s = max(i for i in range(deg, len(k) - deg - 1) if k[i] <= u)
    if sum(1 for x in k if abs(x - u) < 1e-12) >= deg:
        raise ValueError("the knot is already full there")
    Q = []
    for i in range(len(H) + 1):
        if i <= s - deg:
            Q.append(H[i])
        elif i > s:
            Q.append(H[i - 1])
        else:
            al = (u - k[i]) / (k[i + deg] - k[i])
            Q.append((1 - al) * H[i - 1] + al * H[i])
    Q = np.array(Q)
    nw = Q[:, 3]
    pts = [tuple(map(float, q)) for q in Q[:, :3] / nw[:, None]]
    return deg, k[:s + 1] + [float(u)] + k[s + 1:], pts, None if w is None else [float(x) for x in nw]


class SURFCORE_OT_curve_insert(_Edit, bpy.types.Operator):
    """Insert edit point / knot: one more CV without changing the shape (Alias' Insert, Type Span: the curve keeps
    its parameter range and knots)"""
    bl_idname = "surfcore.curve_insert"
    bl_label = "Insert Knot"
    at: FloatProperty(name="At (0..1)", default=0.5, min=0.001, max=0.999,
                      description="Where, as a fraction of the curve's parameter range")

    def execute(self, context):
        cs = self.curves(context)
        if not cs:
            return {'CANCELLED'}
        for o in cs:
            crv = world(o)
            a, b = float(crv[1][crv[0]]), float(crv[1][-crv[0] - 1])
            try:
                u = a + self.at * (b - a)
                replace_curve(o, insert_knot_periodic(crv, u) if _is_periodic(crv) else insert_knot(crv, u))
            except ValueError as e:
                self.report({'WARNING'}, f"{o.name}: {e}")
        return {'FINISHED'}


def _is_periodic(crv):
    deg, k = crv[0], crv[1]
    return not (all(abs(x - k[0]) < 1e-12 for x in k[:deg + 1]) and all(abs(x - k[-1]) < 1e-12 for x in k[-deg - 1:]))


def insert_knot_periodic(crv, u):
    """Insert on a closed (periodic) curve as Alias 2027.1 (alias_check/INSERT_2027.md): one knot at u, the curve
    stays periodic with one CV more and its shape. The curve is unrolled over three periods, the knot goes into all
    three, and one period of the result is the new periodic curve."""
    deg, k, P, w = crv
    k = [float(x) for x in k]
    m = len(P) - deg
    a, L = k[deg], k[-deg - 1] - k[deg]
    kk = list(k)
    while len(kk) < 3 * m + 2 * deg + 1:
        kk.append(kk[len(kk) - m] + L)
    c = (deg, kk, [tuple(P[i % m]) for i in range(3 * m + deg)],
         None if w is None else [float(w[i % m]) for i in range(3 * m + deg)])
    us = a + ((u - a) % L)
    if min(abs(us - x) for x in k) < 1e-12 and sum(1 for x in k if abs(x - us) < 1e-12) >= deg:
        raise ValueError("the knot is already full there")
    for t in (us + L, us, us + 2 * L):
        if c[1][deg] < t < c[1][-deg - 1]:
            c = insert_knot(c, t)
    n = m + 1                                          # distinct CVs of the result
    K = c[1]
    j0 = min(i for i, x in enumerate(K) if x >= a + L - 1e-12)   # the middle period starts at a + L
    s0 = j0 - deg
    knots = [x - L for x in K[s0:s0 + n + 2 * deg + 1]]
    pts = [tuple(map(float, q)) for q in c[2][s0:s0 + n + deg]]
    W = None if c[3] is None else [float(x) for x in c[3][s0:s0 + n + deg]]
    return deg, knots, pts, W


def detach_periodic(crv, u):
    """Alias' Detach on a closed (periodic) curve (alias_check/DETACH_2027.md): one open curve that starts and ends
    at the parameter u, the shape unchanged, the original's knot values kept (range u .. u + period)."""
    deg, k, P, w = crv
    k = [float(x) for x in k]
    m = len(P) - deg                                  # the distinct CVs
    a, L = k[deg], k[-deg - 1] - k[deg]
    kk = list(k)
    while len(kk) < 3 * m + 2 * deg + 1:              # three periods
        kk.append(kk[len(kk) - m] + L)
    PP = [tuple(P[i % m]) for i in range(3 * m + deg)]
    WW = None if w is None else [float(w[i % m]) for i in range(3 * m + deg)]
    us = a + ((u - a) % L)                            # u within one period
    u0 = us + L                                       # ... in the middle period of the unrolled curve
    c = (deg, kk, PP, WW)
    for t in (u0, u0 + L):
        while sum(1 for x in c[1] if abs(x - t) < 1e-12) < deg:
            c = insert_knot(c, t)
    kn = c[1]
    r0 = min(i for i, x in enumerate(kn) if abs(x - u0) < 1e-12)
    r1 = min(i for i, x in enumerate(kn) if abs(x - (u0 + L)) < 1e-12)
    knots = [us] * (deg + 1) + [x - L for x in kn[r0 + deg:r1]] + [us + L] * (deg + 1)
    pts = [tuple(map(float, q)) for q in c[2][r0 - 1:r1]]
    return deg, knots, pts, None if c[3] is None else [float(x) for x in c[3][r0 - 1:r1]]


def open_curve(crv):
    """Alias' Close on a closed (periodic) curve: open it, the same CVs on clamped knots: the closed curve's without its
    last `degree` spans (Alias on uniform knots; uneven ones were not compared)."""
    deg, k, P, w = crv
    m = len(P) - deg                                  # the distinct CVs
    b = [float(x) for x in k[deg:m + 1]]
    b = [x - b[0] for x in b]
    knots = [b[0]] * deg + b + [b[-1]] * deg
    return deg, knots, [tuple(map(float, q)) for q in P[:m]], None if w is None else list(w[:m])


def closing_step(deg, k, rows):
    """Length of the closing spans of Close with Preserve Shape for a curve's CVs (or a surface's CV rows, one step for
    all). Alias' rule is not known (alias_check/CLOSE_2027.md, 33 results): here the mean of gap / (degree x start
    speed). As in all those results a straight curve gets whole spans, any other 0.05 to 0.25 of a (mean) span."""
    kk = [float(x) for x in k]
    ks = sorted(set(kk[deg:len(kk) - deg]))
    span, hs, straight = (ks[-1] - ks[0]) / (len(ks) - 1), [], True
    for P in rows:
        P = np.asarray(P, dtype=np.float64)
        speed0 = deg * np.linalg.norm(P[1] - P[0]) / (kk[deg + 1] - kk[1])
        hs.append(float(np.linalg.norm(P[-1] - P[0])) / (deg * speed0) if speed0 > 0 else 0.0)
        sv = np.linalg.svd(P - P.mean(axis=0), compute_uv=False)
        straight &= bool(len(sv) < 2 or sv[1] <= 1e-6 * sv[0])
    return span if straight else min(max(float(np.mean(hs)), 0.05 * span), 0.25 * span)


def close_curve(crv, preserve=False, h=None):
    """Alias' Object Edit > Close for an open curve (alias_check/CLOSE_2027.md).
    preserve False (Alias' default): the same CVs as a periodic curve (the shape changes) on the original's knots plus
    `degree` closing spans (v0.423.0): the first as long as the last span, the last as the first span, those between
    (for degree 1 and 2 all) as the shorter of the two.
    preserve True (Preserve Shape): the original's knots plus `degree` closing spans of length h; the CVs are the
    blossoms of the end pieces, so the curve is unchanged on its old range (Alias' CVs exactly for a given h).
    h: closing_step, unless given."""
    deg, k, P, w = crv
    P = np.asarray(P, dtype=np.float64)
    m = len(P)
    if m < deg + 1:
        raise ValueError("too few CVs to close")
    if not preserve:
        b = [float(x) for x in k[deg:len(k) - deg]]
        first, last = b[1] - b[0], b[-1] - b[-2]
        add = [min(first, last)] * deg
        if deg >= 3:
            add[0], add[-1] = last, first
        for s in add:
            b.append(b[-1] + s)
        L = b[-1] - b[0]
        knots = [x - L for x in b[-deg - 1:-1]] + b + [x + L for x in b[1:deg + 1]]
        pts = [tuple(map(float, q)) for q in P] + [tuple(map(float, q)) for q in P[:deg]]
        return deg, knots, pts, None if w is None else list(w) + list(w[:deg])
    if w is not None and any(abs(x - 1.0) > 1e-12 for x in w):
        raise ValueError("Preserve Shape: rational curves are not supported")
    ks = sorted(set(float(x) for x in k[deg:len(k) - deg]))
    T0, T1 = ks[0], ks[-1]
    if h is None:
        h = closing_step(deg, k, [P])
    brk = [float(x) for x in k[deg:len(k) - deg]] + [T1 + h * i for i in range(1, deg)]     # (repeated knots kept)
    L = T1 - T0 + deg * h
    nb = len(brk)                                     # distinct CVs of the closed curve
    ext = [x - L for x in brk[-deg:]] + brk + [x + L for x in brk[:deg + 1]]
    spans = list(zip(ks[:-1], ks[1:]))
    from math import comb
    from itertools import combinations

    def piece(a, b):                                  # monomial coefficients in (t - a) of the span [a, b]
        ts = np.linspace(a, b, deg + 1)
        V = np.vander(ts - a, deg + 1, increasing=True)
        return np.linalg.solve(V, basis_matrix(k, deg, ts) @ P)

    Q = []
    for i in range(nb):
        lo, hi = ext[i], ext[i + deg + 1]
        a, b = next(((x, y) for x, y in spans if y > lo + 1e-12 and x < hi - 1e-12), spans[0])
        C = piece(a, b)
        args = [x - a for x in ext[i + 1:i + deg + 1]]
        q = np.zeros(3)
        for kd in range(deg + 1):
            e = sum(np.prod(c) for c in combinations(args, kd)) if kd else 1.0
            q += C[kd] * e / comb(deg, kd)
        Q.append(q)
    knots = [float(x) for x in ext]
    pts = [tuple(map(float, q)) for q in Q] + [tuple(map(float, q)) for q in Q[:deg]]
    return deg, knots, pts, None


class SURFCORE_OT_curve_close(_Edit, bpy.types.Operator):
    """Close: make an open curve periodic (closed), or open a closed one, as Alias' Object Edit > Close"""
    bl_idname = "surfcore.curve_close"
    bl_label = "Close Curve"
    bl_options = {'REGISTER', 'UNDO'}

    preserve_shape: bpy.props.BoolProperty(
        name="Preserve Shape", default=False,
        description="Keep the curve's shape and add closing spans (Alias: off; off makes the same CVs periodic)")

    def execute(self, context):
        cs = self.curves(context)
        if not cs:
            return {'CANCELLED'}
        for o in cs:
            crv = world(o)
            try:
                new = open_curve(crv) if _is_periodic(crv) else close_curve(crv, self.preserve_shape)
            except ValueError as e:
                self.report({'INFO'}, f"{o.name}: {e}")
                continue
            replace_curve(o, new)
        return {'FINISHED'}


def crossing_plane(a, b):
    """Project Tangent's tangent plane from two intersecting curves (Alias' alternative input): a flat bilinear
    surface through their crossing, U along the first curve's tangent there, V along the second's (both as the
    curves run). ValueError when they do not cross or are parallel there."""
    sc = _sc()
    ta, tb, dist = closest_between(a, b)
    ua, qa = sc.curve_closest(a, tuple(sc.curve_eval(b, _denorm(b, tb), 0)[0]))
    ub, qb = sc.curve_closest(b, tuple(qa))
    size = max(float(np.ptp(np.asarray(a[2], dtype=float), axis=0).max()),
               float(np.ptp(np.asarray(b[2], dtype=float), axis=0).max()), 1e-9)
    if float(np.linalg.norm(np.array(qa) - np.array(qb))) > 1e-4 * size:
        raise ValueError("the two curves do not intersect")
    da, db = np.array(sc.curve_eval(a, ua, 1)[1]), np.array(sc.curve_eval(b, ub, 1)[1])
    da, db = da / max(np.linalg.norm(da), 1e-300), db / max(np.linalg.norm(db), 1e-300)
    if np.linalg.norm(np.cross(da, db)) < 1e-6:
        raise ValueError("the two curves are tangent where they cross: they span no plane")
    c = 0.5 * (np.array(qa) + np.array(qb))
    L = 100.0 * size
    pts = [tuple(map(float, c + (2 * i - 1) * L * da + (2 * j - 1) * L * db)) for i in range(2) for j in range(2)]
    return (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2, pts, None)


def _denorm(c, t):
    a, b = _domain(c)
    return a + (b - a) * t


def project_tangent(crv, S, opts, crossing=False):
    """Project Tangent (the operator's options as a dict): the end of the curve nearest the surface S gets its tangent there; crossing:
    S is the plane of two curves. Returns (curve, {"p": the end, "dir": its tangent into the curve, "length": for Scale 1, "n":
    the normal, "u": the U direction, "stats": Alias' Tangent Stats}) or None: the tangent has no direction in the plane."""
    sc = _sc()
    d, k, p, w = crv
    p = [np.array(q, dtype=float) for q in p]
    ends = []
    for i0, i1, i2 in ((0, 1, 2), (len(p) - 1, len(p) - 2, len(p) - 3)):
        u, v, dist = sc.surface_closest(S, tuple(p[i0]))
        ends.append((dist, i0, i1, i2, u, v))
    dist, i0, i1, i2, u, v = min(ends)
    D = [[np.array(x, dtype=float) for x in row] for row in sc.surface_derivs(S, u, v, 2)]
    su, sv = D[1][0], D[0][1]
    n = np.cross(su, sv)
    if np.linalg.norm(n) < 1e-300:
        pts, nrms = sc.surface_eval(S, [(u, v)])
        n = np.array(nrms[0], dtype=float)
    n /= max(np.linalg.norm(n), 1e-300)
    t = p[i1] - p[i0]
    length = float(np.linalg.norm(t))
    if opts["align"] == "NORMAL":
        tp = t - n * np.dot(t, n)
    elif opts["align"] == "ALONG_NORMAL":          # Alias 2027.1: the forward tangent along +(Su x Sv)
        tp = -n
    elif crossing:                          # two curves, as Alias 2027.1 (2026-12-13, three cases): Align U
        e = (su if opts["align"] == "U" else sv)  # along the first curve with the old tangent's sense, Align V
        e = e / max(np.linalg.norm(e), 1e-300)  # the end tangent along the second curve as it runs
        if opts["align"] == "U":
            tp = e if np.dot(t, e) > 0 else -e
        else:
            tp = -e
    else:                                   # as Alias (two cases): the curve leaves along +U or -V
        tp = -su if opts["align"] == "U" else sv  # (tp points from the end into the curve)
    if np.linalg.norm(tp) < 1e-300:
        return None                            # the tangent is along the normal: no direction in the plane
    tp = tp / np.linalg.norm(tp)
    if opts["reverse"] and opts["align"] not in ("U", "V"):  # Alias: Reverse leaves Align U / V
        tp = -tp
    if abs(opts["rotation"]) > 0:
        a = math.radians(opts["rotation"])
        tp = tp * math.cos(a) + np.cross(n, tp) * math.sin(a)
    if abs(opts["tangent_angle"]) > 0:          # as Alias: a right-handed turn about the U direction
        a = math.radians(opts["tangent_angle"])
        ax = su / max(np.linalg.norm(su), 1e-300)
        tp = tp * math.cos(a) + np.cross(ax, tp) * math.sin(a) + ax * np.dot(ax, tp) * (1.0 - math.cos(a))
    proj = np.linalg.norm(t - n * np.dot(t, n))
    ln = length if opts["keep_length"] or opts["align"] != "NORMAL" else float(proj)
    p[i0] = np.array(D[0][0])
    p[i1] = p[i0] + tp * ln * opts["scale"]
    if opts["control"] == "CURVATURE" and d >= 2 and len(p) >= 3 and i2 not in (i0, i1):
        p = _match_normal_curvature(d, k, p, w, i0, i2, D, n)
    new = (d, k, [tuple(map(float, q)) for q in p], w)
    at = {"p": p[i0], "dir": tp, "length": float(ln), "n": n, "u": su / max(np.linalg.norm(su), 1e-300), "stats": ""}
    try:                                    # Tangent Stats as Alias: the end point and the derivative C'(t) there
        from .units import mm_per_unit
        mm = mm_per_unit(bpy.context.scene)
        ta, tb = _domain(new)
        pos, der = sc.curve_eval(new, float(ta if i0 == 0 else tb), 1)
        at["stats"] = ("Position  %s\nVector  %s" % (" ".join("%.4f" % (x * mm) for x in pos),
                                                     " ".join("%.4f" % (x * mm) for x in der)))
    except Exception:
        at["stats"] = ""
    return new, at


class SURFCORE_OT_curve_project_tangent(bpy.types.Operator):
    """Project Tangent: make the curve's end tangent lie in the tangent plane of a picked surface, or of the plane
    of two curves that intersect at its end (pick the curve, then the two intersecting curves)"""
    bl_idname = "surfcore.curve_project_tangent"
    bl_label = "Project Tangent"
    bl_options = {'REGISTER', 'UNDO'}
    # Alias' Project Tangent Adjustment window (alias_check/PROJECT_TANGENT_2027.md). Measured in Alias: the default
    # (Tangent, Normal, Scale 1, Rotation 0, Tangent Angle 0) projects the end tangent into the tangent plane, length
    # kept; Scale multiplies the tangent, Rotation turns it about the normal Su x Sv (right-handed), Tangent Angle
    # turns it about the surface's U direction (right-handed), Align U / V give the end tangent +U / -V whatever the
    # curve's direction (two cases; with two curves: U with the old tangent's sense along the first, V along the second as it runs). Normal chosen again in Alias' list lays the tangent along the surface normal, Reverse
    # turns that round and leaves Align U / V as they are (Normal along, v0.340.0). Not matched: Curvature on a doubly
    # curved surface (Alias 5 % more curvature), Alias' approximate frame at the end (0.5 - 3 deg off).
    control: EnumProperty(name="Transform Control", items=[
        ("TANGENT", "Tangent", "Move the second CV from the end: the end tangent lies in the surface's tangent plane"),
        ("CURVATURE", "Curvature", "Also move the third CV: the curve's curvature across the surface equals the "
                                   "surface's normal curvature in the tangent's direction (G2)")], default="TANGENT")
    align: EnumProperty(name="Tangent Align", items=[
        ("NORMAL", "Normal", "The tangent projected into the tangent plane (square to the surface normal; Alias' "
                             "starting state)"),
        ("ALONG_NORMAL", "Normal (along)", "The tangent along the surface normal, as Alias' Normal chosen again in "
                                           "its list"),
        ("U", "U", "The end tangent along the surface's +U direction (as Alias)"),
        ("V", "V", "The end tangent along the surface's -V direction (as Alias)")], default="NORMAL")
    reverse: BoolProperty(name="Reverse", default=False, description="Turn the tangent round (Normal (along): the "
                                                                      "other side of the surface, as Alias; no effect "
                                                                      "on Align U / V, as Alias)")
    scale: FloatProperty(name="Scale", default=1.0, min=0.0, soft_max=10.0,
                         description="Tangent length: this times the original length")
    rotation: FloatProperty(name="Rotation", default=0.0, soft_min=-180.0, soft_max=180.0,
                            description="Turn the tangent about the surface normal (degrees)")
    tangent_angle: FloatProperty(name="Tangent Angle", default=0.0, soft_min=-90.0, soft_max=90.0,
                                 description="Turn the tangent out of the tangent plane about the surface's U "
                                             "direction (degrees, as Alias)")
    keep_length: BoolProperty(name="Keep tangent length", default=True)
    history: BoolProperty(name="Create History", default=True,
                          description="The curve's end follows when the surface changes (Alias: on, mo_tanproj_create_history)")
    stats: StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'},
                          description="Alias' Tangent Stats of the last curve: end position and end derivative (mm)")

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "control", expand=True)
        lay.prop(self, "align", expand=True)
        lay.prop(self, "reverse")
        for p in ("scale", "rotation", "tangent_angle", "keep_length", "history"):
            lay.prop(self, p)
        if self.stats:                              # Alias' Tangent Stats (Position, Vector), in mm as Alias
            box = lay.box()
            box.label(text="Tangent Stats")
            for line in self.stats.split("\n"):
                box.label(text=line)

    def execute(self, context):
        from . import is_surface, surface_tuple
        cs = picked_curves(context)
        ss = [o for o in context.selected_objects if is_surface(o)]
        crossing = False
        if cs and not ss and len(cs) >= 3:      # Alias: two intersecting curves give the tangent plane
            crossing = True
            try:
                S = crossing_plane(world(cs[-2]), world(cs[-1]))
            except ValueError as e:
                self.report({'WARNING'}, f"Project Tangent: {e}")
                return {'CANCELLED'}
            cs = cs[:-2]
        elif not cs or not ss:
            self.report({'INFO'}, "Pick a curve and the surface it ends on (or two curves intersecting at its end)")
            return {'CANCELLED'}
        else:
            S = surface_tuple(ss[0], world=True)
        import json
        from .curvehist import TAN_KEY, tangent_made, tangent_start
        from .history import _json
        from .surftools import BUILD_KEY
        opts = {n: getattr(self, n) for n in ("control", "align", "reverse", "scale", "rotation", "tangent_angle", "keep_length")}
        inputs = {"curves": [c.name for c in picked_curves(context)[-2:]], "surfaces": []} if crossing else \
            {"curves": [], "surfaces": [ss[0].name]}
        for o in cs:
            old = _json(o, BUILD_KEY) or {}
            # opened again by Query Edit (its own history, the same inputs): from the curve as it was before the tool, as Align;
            # a plain second run starts from the curve as it is (as before there was history)
            again = bool(getattr(self, "sc_reopen", "")) and (BUILD_KEY not in o or old.get("tool") == "PROJTAN"
                                                              and all(old.get(x) == v for x, v in inputs.items()))
            crv = tangent_start(o) if again else world(o)
            got = project_tangent(crv, S, opts, crossing)
            if got is None:
                continue                            # the tangent is along the normal: no direction in the plane
            new, at = got
            replace_curve(o, new)
            self.stats = at["stats"]
            if self.history and (BUILD_KEY not in o or old.get("tool") == "PROJTAN"):
                o[BUILD_KEY] = json.dumps({"tool": "PROJTAN", **inputs, "crossing": crossing, **opts})
                tangent_made(o, crv)
            elif not self.history and old.get("tool") == "PROJTAN":
                del o[BUILD_KEY]
                if TAN_KEY in o:
                    del o[TAN_KEY]
            if len(cs) == 1:                        # Alias: "Select a handle to adjust"
                from . import curveman, meshman
                curveman.note_tangent(o, crv, S, opts, crossing)
                meshman.made(self, o)
        return {'FINISHED'}


def _match_normal_curvature(d, k, p, w, i0, i2, D, n):
    """Move the third CV from the end (i2) along the surface normal so that the curve's second derivative
    across the surface (n . C'') equals the surface's: n . (Suu du^2 + 2 Suv du dv + Svv dv^2) for the
    (du, dv) of the curve's end velocity in the tangent plane (equal normal curvature: G2 to the surface)."""
    sc = _sc()
    crv = (d, k, [tuple(map(float, q)) for q in p], w)
    a, b = _domain(crv)
    ue = a if i0 == 0 else b
    ev = sc.curve_eval(crv, ue, 2)
    c1, c2 = np.array(ev[1], dtype=float), np.array(ev[2], dtype=float)
    su, sv = D[1][0], D[0][1]
    J = np.stack([su, sv], axis=1)
    duv, *_ = np.linalg.lstsq(J, c1 - n * np.dot(c1, n), rcond=None)
    du, dv = float(duv[0]), float(duv[1])
    want = float(np.dot(n, D[2][0] * du * du + 2.0 * D[1][1] * du * dv + D[0][2] * dv * dv))
    q = [x.copy() for x in p]
    q[i2] = q[i2] + n                               # the effect of the CV on C'' is linear: measure it
    c2b = np.array(sc.curve_eval((d, k, [tuple(map(float, x)) for x in q], w), ue, 2)[2], dtype=float)
    gain = float(np.dot(n, c2b - c2))
    if abs(gain) < 1e-300:
        return p
    p = [x.copy() for x in p]
    p[i2] = p[i2] + n * ((want - float(np.dot(n, c2))) / gain)
    return p


def _curve_normal(crv):
    """Normal of a planar curve's plane, or None for a straight curve."""
    sc = _sc()
    pts = np.array(sc.curve_polyline(crv, 8), dtype=float)
    c = pts - pts.mean(axis=0)
    _u, s, vt = np.linalg.svd(c, full_matrices=False)
    if len(s) < 2 or s[1] <= 1e-9 * max(s[0], 1e-300):
        return None, vt[0]                      # straight: (None, its direction)
    return vt[2], vt[0]


def combine_curves(a, b, tol, axes=None, rule="ALIAS"):
    """Combine Curves (Alias): the 3D curve whose views along the two curves' plane normals are
    the two planar curves (a plan and an elevation, for instance). Alias' own construction (curvefit.combine: an interpolation of
    exact points; Alias adds points where a view is 0.1 mm off, ten times `tol` here; alias_check/COMBINE_2027.md): its
    number of spans in 95 of 98 recorded cases. For a curve that does not run one way along the axis the views share, and for
    histories made before v0.435.0 (rule "FIT"; there only a straight first curve took Alias' way), a fit is made instead: the points are exact, the
    result is a degree 3 curve with uniform spans, as few as fit within the tolerance. axes: the two projection directions (Automatic Direction off: the axes the
    curves are seen along), else each curve's plane normal. Returns (curve, largest deviation, note)."""
    sc = _sc()
    if axes is not None:
        na, nb = (np.array(v, dtype=np.float64) for v in axes)
        da = db = None
    else:
        na, da = _curve_normal(a)
        nb, db = _curve_normal(b)
    if na is None and nb is None:
        raise ValueError("both curves are straight lines: their planes are not defined")
    if na is None:                             # a straight curve lies in the plane square to the other curve's
        na = np.cross(nb, da)
    if nb is None:
        nb = np.cross(na, db)
    if min(np.linalg.norm(na), np.linalg.norm(nb)) < 1e-6:
        raise ValueError("the straight curve runs along the direction the other one is seen from")
    na, nb = na / np.linalg.norm(na), nb / np.linalg.norm(nb)
    d = np.cross(na, nb)
    if np.linalg.norm(d) < 1e-6:
        raise ValueError("the two curves lie in parallel planes (draw them in two different views)" if axes is None
                         else "the two directions are the same axis")
    d /= np.linalg.norm(d)
    if rule == "ALIAS" or _curve_normal(a)[0] is None:
        r = curvefit.combine(a, b, na, nb, 10.0 * tol)
        if r is not None:
            return r

    def rng(c):
        return c[1][c[0]], c[1][len(c[1]) - c[0] - 1]

    def pt(c, u):
        return np.array(sc.curve_eval(c, float(u), 0)[0])

    a0, a1 = rng(a)
    b0, b1 = rng(b)
    spans_a = max(len(set(a[1])) - 1, 1)
    spans_b = max(len(set(b[1])) - 1, 1)
    ub = np.linspace(b0, b1, 64 * spans_b + 1)
    sb = np.array([pt(b, u) @ d for u in ub])

    s_lo, s_hi = float(sb.min()), float(sb.max())

    def b_at(s, near):
        """Parameter on b where b·d = s (the crossing nearest to the last one), or None. Within the tolerance beyond b's
        ends counts as its end (the two views' ends agree only to rounding)."""
        if s_lo - tol <= s <= s_hi + tol:
            s = min(max(s, s_lo), s_hi)
        hits = []
        for k in range(len(ub) - 1):
            lo_s, hi_s = sb[k], sb[k + 1]
            if (lo_s - s) * (hi_s - s) <= 0 and lo_s != hi_s:
                hits.append(k)
        if not hits:
            return None
        k = min(hits, key=lambda i: abs(ub[i] - near)) if near is not None else hits[0]
        lo, hi = ub[k], ub[k + 1]
        flo = sb[k] - s
        for _ in range(60):
            m = 0.5 * (lo + hi)
            fm = pt(b, m) @ d - s
            if fm * flo > 0:
                lo, flo = m, fm
            else:
                hi = m
        return 0.5 * (lo + hi)

    pts, near, skipped = [], None, 0
    us = [float(x) for x in np.linspace(a0, a1, 100 * (spans_a + spans_b) + 101)]
    on = [b_at(pt(a, u) @ d, None) is not None for u in us]
    for k in range(len(us) - 1, 0, -1):           # where a leaves b's range: the exact place, not the last sample before it
        if on[k] != on[k - 1]:
            lo, hi = (us[k], us[k - 1]) if on[k] else (us[k - 1], us[k])
            for _ in range(50):
                m = 0.5 * (lo + hi)
                if b_at(pt(a, m) @ d, None) is None:
                    hi = m
                else:
                    lo = m
            us.insert(k, lo)
    for u in us:
        pa = pt(a, u)
        v = b_at(pa @ d, near)
        if v is None:
            skipped += 1
            continue
        near = v
        pb = pt(b, v)
        M = np.column_stack([na, -nb])           # pa + t na = pb + r nb
        t, _r = np.linalg.lstsq(M, pb - pa, rcond=None)[0]
        pts.append(tuple(map(float, pa + t * na)))
    if len(pts) < 8:
        raise ValueError("the curves do not overlap along the axis the two views share")
    check = pts[::max(1, len(pts) // 200)] + [pts[-1]]
    best = None
    for spans in range(1, 129):
        crv = sc.curve_fit(pts, 3, spans)
        dev = max(float(np.linalg.norm(np.array(sc.curve_closest(crv, p)[1]) - p)) for p in check)
        if best is None or dev < best[1]:
            best = (crv, dev)
        if dev <= tol:
            break
    note = f"{skipped} sample(s) of the first curve lie beyond the second curve" if skipped else ""
    return best[0], best[1], note


# --------------------------------------------------------------------------- Align (curve to curve)

class SURFCORE_OT_curve_align(_Edit, bpy.types.Operator):
    """Align (Alias Object Edit, curves): move the end CVs of the first picked curve so it meets the second
    (the master) with G0 to G3 continuity; the other CVs stay"""
    bl_idname = "surfcore.curve_align"
    bl_label = "Align"
    need = 2
    continuity: EnumProperty(name="Continuity", items=[("G0", "G0", "Position"), ("G1", "G1", "Tangent"),
                                                       ("G2", "G2", "Curvature"),
                                                       ("G3", "G3", "Curvature derivative")], default="G0")
    tangent_scale: FloatProperty(name="Tangent Scale", default=1.0, min=0.05, max=20.0,
                                 description="Length of the tangent CV leg; 1 keeps the curve's own (as Alias)")
    history: BoolProperty(name="Create History", default=True,
                          description="The curve is aligned again whenever the master changes")
    sc_ends: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):
        cs = self.curves(context)
        if not cs:
            return {'CANCELLED'}
        from .curvealign import run
        return run(self, context, cs[0], cs[1])


def mirror_curve(crv, plane):
    """The mirror image of a world-space curve across the plane X, Y or Z = 0, its direction kept."""
    deg, knots, pts, w = crv
    k = "XYZ".index(plane)
    return deg, knots, [tuple(-c if i == k else c for i, c in enumerate(p)) for p in pts], w


def update_curve_build(ob, spec, cuts=None):
    """History for curves made by curve tools (sc_build on a curve): recompute and write."""
    if spec["tool"] == "CURVEFILLET":
        update_fillet_build(ob, spec, {} if cuts is None else cuts)
        return
    if spec["tool"] == "FILLETCOS":              # a fillet's contact line (Trim Type Curves on Surface)
        from .surftools import update_contact_curve
        update_contact_curve(ob, spec)
        return
    if spec["tool"] == "TRIM":
        update_trim_build(ob, spec)
        return
    if spec["tool"] == "OFFSET_CURVE":
        update_offset_build(ob, spec)
        return
    if spec["tool"] == "OBJOFFSET_CURVE":        # Object Edit > Offset
        from .objoffset import update_curve
        update_curve(ob, spec)
        return
    if spec["tool"] == "FEATUREMOD_CURVE":       # Object Edit > Feature Modifier
        from .featuremod import update_curve
        update_curve(ob, spec)
        return
    if spec["tool"] == "FDESIGN_CURVE":          # Object Edit > FDesign
        from .fdesign import update_curve
        update_curve(ob, spec)
        return
    if spec["tool"] == "OFFSET_CHAIN":           # offsets of connected curves (Restore Connection)
        update_offset_chain_build(ob, spec)
        return
    if spec["tool"] == "GEOMAP":               # Geometry Mapping with Create History
        from .surfedit import update_geometry_map
        update_geometry_map(ob, spec)
        return
    if spec["tool"] == "PROFILETOUCH":         # Profile's Touch line
        from .surftools import update_touch_line
        update_touch_line(ob, spec)
        return
    if spec["tool"] == "FIT":                  # Fit Curve with Create History (Alias default)
        update_fit_build(ob, spec)
        return
    if spec["tool"] == "ALIGN":
        from .curvealign import update
        update(ob, spec)
        return
    if spec["tool"] in ("PROJECT", "INTERSECT", "ISOANGLE"):     # Project, Intersect, Iso Angle curves with Create History
        from .curvehist import update
        update(ob, spec)
        return
    if spec["tool"] == "PROJTAN":              # Project Tangent with Create History (on the curve itself)
        from .curvehist import update_tangent
        update_tangent(ob, spec)
        return
    if spec["tool"] == "SURFEVAL":             # Highlights, Curvature, Contour, Horizon
        from .surfeval import update
        update(ob, spec)
        return
    if spec["tool"] == "MESHPROJNORMAL":       # Mesh Project Normal (Alias: follows the input curve)
        from .meshtools import update_project_normal
        update_project_normal(ob, spec)
        return
    if spec["tool"] == "MESHPROJCURVE":        # Mesh Project Curve (likewise)
        from .meshtools import update_project_curve
        update_project_curve(ob, spec)
        return
    if spec["tool"] == "TUBOFFCOS":            # Tubular Offset's offset curves on surface
        from .tuboffset import update_offset_cos
        update_offset_cos(ob, spec)
        return
    if spec["tool"] == "MIRROR":               # Mirrored Copy (surfedit.py)
        src = object_named(spec["curves"][0])
        if src is None:
            raise ValueError("the original curve is missing")
        replace_curve(ob, mirror_curve(world(src), spec.get("plane", "Y")))
        return
    if spec["tool"] == "COMBINE":
        cs = [object_named(n) for n in spec["curves"]]
        if any(c is None for c in cs):
            raise ValueError("an input curve is missing")
        crv, _dev, _note = combine_curves(world(cs[0]), world(cs[1]), spec["tolerance"], spec.get("axes"), spec.get("rule", "FIT"))
        replace_curve(ob, crv)


AXES3 = [("X", "X", "Along X"), ("Y", "Y", "Along Y"), ("Z", "Z", "Along Z")]


class SURFCORE_OT_combine_curves(_Edit, bpy.types.Operator):
    """Combine Curves: one 3D curve from two planar curves drawn in two views (a plan and an elevation):
    seen along each curve's plane normal, the new curve looks like that curve"""
    bl_idname = "surfcore.combine_curves"
    bl_label = "Combine Curves"
    need = 2
    tolerance: FloatProperty(name="Tolerance", default=0.00001, min=1e-9, unit='LENGTH', precision=5,
                             description="Largest distance from the exact curve (Alias' construction tolerance, "
                                         "0.01 mm)")
    automatic_direction: BoolProperty(name="Automatic Direction", default=True,
                                      description="Work out each curve's projection axis from its plane (Alias: "
                                                  "leave it on unless it guesses wrong); off: the axes below")
    direction_1: EnumProperty(name="Curve 1 Axis", default="Z", items=AXES3,
                              description="Automatic Direction off: the axis the first curve is seen along")
    direction_2: EnumProperty(name="Curve 2 Axis", default="Y", items=AXES3,
                              description="Automatic Direction off: the axis the second curve is seen along")
    history: BoolProperty(name="Create History", default=True,
                          description="The curve follows when one of the two curves changes")

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "tolerance")
        lay.prop(self, "automatic_direction")
        if not self.automatic_direction:
            col = lay.column(align=True)
            col.prop(self, "direction_1")
            col.prop(self, "direction_2")
        lay.prop(self, "history")

    def execute(self, context):
        cs = self.curves(context)
        if not cs:
            return {'CANCELLED'}
        a, b = cs[0], cs[1]
        axes = None
        if not self.automatic_direction:
            axes = [[1.0 if c == d else 0.0 for c in "XYZ"] for d in (self.direction_1, self.direction_2)]
        try:
            crv, dev, note = combine_curves(world(a), world(b), self.tolerance, axes)
        except ValueError as e:
            hint = "" if axes is not None else "; turn Automatic Direction off and set the axes"
            self.report({'WARNING'}, f"Combine Curves: {e}{hint}")
            return {'CANCELLED'}
        ob = new_curve(context, "combine", crv, a)
        if self.history:
            import json
            from .surftools import BUILD_KEY
            ob[BUILD_KEY] = json.dumps({"tool": "COMBINE", "curves": [a.name, b.name], "surfaces": [],
                                        "tolerance": self.tolerance, "axes": axes, "rule": "ALIAS"})
        _select(context, [ob])
        from .units import mm_per_unit
        spans = len(set(crv[1])) - 1
        self.report({'WARNING'} if dev > self.tolerance * (10.0 if "as Alias" in note else 1.0) else {'INFO'},
                    f"Combine Curves: degree 3, {spans} spans, deviation {dev * mm_per_unit(context.scene):.4f} mm"
                    + (f" ({note})" if note else ""))
        return {'FINISHED'}


class SURFCORE_OT_add_points(bpy.types.Operator):
    """Add Points: new CVs continue a curve at its nearer end, as if it were still being drawn
    (click the curve, then the CVs; Tab types a point, Backspace removes the last, Enter: done)"""
    bl_idname = "surfcore.add_points"
    bl_label = "Add Points"
    bl_options = {'REGISTER'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        from .curves import start_add
        cs = picked_curves(context)
        if cs:
            msg = start_add(context, cs[-1])
            if msg:
                self.report({'WARNING'}, msg)
                return {'CANCELLED'}
        try:
            bpy.ops.wm.tool_set_by_id(name="surfcore.add_points_tool", space_type='VIEW_3D')
        except RuntimeError as e:
            self.report({'WARNING'}, f"Add Points: {e}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Add Points: {cs[-1].name}, click the new CVs" if cs else
                    "Add Points: click the curve to add CVs to")
        return {'FINISHED'}


# --------------------------------------------------------------------------- Curve Section

def _basis_ders(knots, deg, n, u, nd):
    """Values and derivatives up to nd of the n B-spline basis functions at u (rows: derivative order)."""
    k = np.asarray(knots, dtype=np.float64)
    span = deg
    while span < n - 1 and u >= k[span + 1]:
        span += 1
    out = np.zeros((nd + 1, n))
    # Piegl & Tiller A2.3
    ndu = np.zeros((deg + 1, deg + 1))
    ndu[0, 0] = 1.0
    left = np.zeros(deg + 1)
    right = np.zeros(deg + 1)
    for j in range(1, deg + 1):
        left[j] = u - k[span + 1 - j]
        right[j] = k[span + j] - u
        saved = 0.0
        for r in range(j):
            ndu[j, r] = right[r + 1] + left[j - r]
            temp = ndu[r, j - 1] / ndu[j, r]
            ndu[r, j] = saved + right[r + 1] * temp
            saved = left[j - r] * temp
        ndu[j, j] = saved
    ders = np.zeros((nd + 1, deg + 1))
    ders[0] = ndu[:, deg]
    a = np.zeros((2, deg + 1))
    for r in range(deg + 1):
        s1, s2 = 0, 1
        a[0, 0] = 1.0
        for kk in range(1, nd + 1):
            d = 0.0
            rk, pk = r - kk, deg - kk
            if r >= kk:
                a[s2, 0] = a[s1, 0] / ndu[pk + 1, rk]
                d = a[s2, 0] * ndu[rk, pk]
            j1 = 1 if rk >= -1 else -rk
            j2 = kk - 1 if r - 1 <= pk else deg - r
            for j in range(j1, j2 + 1):
                a[s2, j] = (a[s1, j] - a[s1, j - 1]) / ndu[pk + 1, rk + j]
                d += a[s2, j] * ndu[rk + j, pk]
            if r <= pk:
                a[s2, kk] = -a[s1, kk - 1] / ndu[pk + 1, r]
                d += a[s2, kk] * ndu[r, pk]
            ders[kk, r] = d
            s1, s2 = s2, s1
    rr = deg
    for kk in range(1, nd + 1):
        ders[kk] *= rr
        rr *= deg - kk
    out[:, span - deg:span + 1] = ders[:nd + 1] if nd <= deg else np.vstack([ders, np.zeros((nd - deg, deg + 1))])[:nd + 1]
    return out


SLICE_D1_WEIGHT = 60.0 / 11.0     # Alias' slice curve: least integral of D2^2 + 60/11 D1^2 (unit spans;
                                  # alias_check/CURVE_SECTION_2027.md, six cases exact)


def fair_interp(points, deg=3):
    """Alias Curve Section > Slice > Create Curve: the degree-`deg` curve through the points at unit parameter
    steps (one span between neighbours) with the least integral of D2^2 + 60/11 D1^2; degree 1: the polyline.
    Knots are returned scaled to 0..1."""
    P = np.asarray(points, dtype=np.float64)
    m = len(P) - 1
    if m < 1:
        raise ValueError("at least two points are needed")
    deg = max(1, int(deg))
    n = m + deg
    k = [0.0] * deg + [float(i) for i in range(m + 1)] + [float(m)] * deg
    if deg == 1:
        cv = P
    else:
        xs, ws = np.polynomial.legendre.leggauss(deg + 2)
        Q = np.zeros((n, n))
        for a in range(m):
            for x, wq in zip(xs, ws):
                u = a + 0.5 + 0.5 * x
                D = _basis_ders(k, deg, n, u, 2)
                Q += 0.5 * wq * (np.outer(D[2], D[2]) + SLICE_D1_WEIGHT * np.outer(D[1], D[1]))
        C = np.array([_basis_ders(k, deg, n, min(float(i), m - 1e-12) if i < m else float(m), 0)[0] for i in range(m + 1)])
        C[-1] = 0.0
        C[-1, -1] = 1.0
        K = np.block([[Q, C.T], [C, np.zeros((m + 1, m + 1))]])
        rhs = np.vstack([np.zeros((n, P.shape[1])), P])
        cv = np.linalg.solve(K, rhs)[:n]
    knots = [x / m for x in k]
    return deg, knots, [tuple(map(float, p)) for p in cv], None


def _samples(crv, per_span=48):
    """(actual parameters, points) at even steps in each span."""
    sc = _sc()
    deg, k = crv[0], crv[1]
    ks = sorted(set(float(x) for x in k[deg:len(k) - deg]))
    us = []
    for a, b in zip(ks, ks[1:]):
        us += list(np.linspace(a, b, per_span, endpoint=False))
    us.append(ks[-1])
    return np.array(us), np.array([sc.curve_eval(crv, float(u), 0)[0] for u in us], dtype=np.float64)


def _domain(crv):
    return float(crv[1][crv[0]]), float(crv[1][len(crv[1]) - crv[0] - 1])


def _clamp(crv, u):
    a, b = _domain(crv)
    return min(max(u, a), b)


def curve_curve_hits(A, B, view=None, tol=1e-5, both=False):
    """Actual parameters on curve A where curve B crosses it: seen along the view direction
    (an orthographic view, Alias' 'visual' intersection), or in 3D when view is None. both: (s on A, t on B) pairs."""
    sc = _sc()
    ua, pa = _samples(A)
    ub, pb = _samples(B)
    if view is not None:
        d = np.asarray(view, dtype=np.float64)
        d = d / np.linalg.norm(d)
        e1 = np.cross(d, [1.0, 0.0, 0.0])
        if np.linalg.norm(e1) < 1e-6:
            e1 = np.cross(d, [0.0, 1.0, 0.0])
        e1 = e1 / np.linalg.norm(e1)
        E = np.array([e1, np.cross(d, e1)])
    else:
        E = np.eye(3)
    qa, qb = pa @ E.T, pb @ E.T
    scale = max(float(np.ptp(pa, axis=0).max()), float(np.ptp(pb, axis=0).max()), 1e-12)
    near = 0.02 * scale
    cands = []
    for i in range(len(qa) - 1):
        a0, a1 = qa[i], qa[i + 1]
        lo, hi = np.minimum(a0, a1), np.maximum(a0, a1)
        for j in range(len(qb) - 1):
            b0, b1 = qb[j], qb[j + 1]
            pad = 1e-9 * scale if view is not None else near
            if (np.maximum(b0, b1) < lo - pad).any() or (np.minimum(b0, b1) > hi + pad).any():
                continue
            if view is not None:                      # 2D segment crossing
                r, s = a1 - a0, b1 - b0
                den = r[0] * s[1] - r[1] * s[0]
                if abs(den) < 1e-300:
                    continue
                w = b0 - a0
                f = (w[0] * s[1] - w[1] * s[0]) / den
                g = (w[0] * r[1] - w[1] * r[0]) / den
                if -1e-9 <= f <= 1 + 1e-9 and -1e-9 <= g <= 1 + 1e-9:
                    cands.append((ua[i] + f * (ua[i + 1] - ua[i]), ub[j] + g * (ub[j + 1] - ub[j])))
            else:
                cands.append((0.5 * (ua[i] + ua[i + 1]), 0.5 * (ub[j] + ub[j + 1])))
    hits = []
    for s, t in cands:
        for _ in range(30):                           # Gauss-Newton on E (A(s) - B(t)) = 0
            da = sc.curve_eval(A, float(s), 1)
            db = sc.curve_eval(B, float(t), 1)
            r = E @ (np.array(da[0]) - np.array(db[0]))
            J = np.column_stack([E @ np.array(da[1]), -(E @ np.array(db[1]))])
            step = np.linalg.lstsq(J, -r, rcond=None)[0]
            s, t = _clamp(A, s + step[0]), _clamp(B, t + step[1])
            if np.linalg.norm(step) < 1e-14 * (1 + abs(s) + abs(t)):
                break
        r = E @ (np.array(sc.curve_eval(A, float(s), 0)[0]) - np.array(sc.curve_eval(B, float(t), 0)[0]))
        if np.linalg.norm(r) <= tol and not any(abs(s - h[0]) < 1e-7 * (1 + abs(h[0])) for h in hits):
            hits.append((float(s), float(t)))
    hits.sort()
    return hits if both else [h[0] for h in hits]


def picked_isoparm(ob, at):
    """The drawn isoparm (or edge) of surface object ob nearest to the world point `at` where it was clicked:
    (curve, "U" / "V", value). Alias' pick of a surface as section geometry gives such an isoparm (its chooser
    lists e.g. 'surface.U=0' / 'surface.U=1'; alias_check/CURVE_SECTION_2027.md)."""
    from . import surface_tuple
    from .isoparms import iso_values, precision_of
    sc = _sc()
    S = surface_tuple(ob, world=True)
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    q = np.asarray(at, dtype=np.float64)
    prec = precision_of(ob)
    best = None
    for const, vals in (("U", iso_values(ku, du, prec)), ("V", iso_values(kv, dv, prec))):
        for x in vals:
            iso = isoparm_curve(S, const, float(x))
            _t, p = sc.curve_closest(iso, tuple(map(float, q)))
            d = float(np.linalg.norm(np.array(p) - q))
            if best is None or d < best[0]:
                best = (d, iso, const, float(x))
    return best[1:] if best else None


def surface_isoparm_hits(A, ob, at, view, tol=1e-5):
    """Curve Section with a surface in an orthographic view, as Alias 2027.1 (alias_check/CURVE_SECTION_2027.md):
    the parameters on curve A where it crosses, as seen along `view`, the surface's drawn isoparm or edge nearest the
    click `at` (not the 3D intersection with the surface: Alias cuts there only in perspective views). On a trimmed
    surface only the isoparm's part inside the trim counts."""
    found = picked_isoparm(ob, at)
    if found is None:
        return []
    iso, const, x = found
    pairs = curve_curve_hits(A, iso, view, tol, both=True)
    if "sc_trim" not in ob or not pairs:
        return [s for s, _t in pairs]
    from .isocurves import _inside_trim
    uv = [((x, t) if const == "U" else (t, x)) for _s, t in pairs]
    inside = _inside_trim(ob, uv)
    return [s for (s, _t), ok in zip(pairs, inside) if ok]


def curve_surface_hits(A, S, tol=1e-5):
    """Actual parameters on curve A where it passes through surface S (untrimmed)."""
    sc = _sc()
    ua, _pa = _samples(A)

    def signed(u):
        p = np.array(sc.curve_eval(A, float(u), 0)[0])
        su, sv, _d = sc.surface_closest(S, tuple(p))
        q, nrm = sc.surface_eval(S, [(su, sv)])
        return float(np.dot(p - np.array(q[0]), np.array(nrm[0]))), float(np.linalg.norm(p - np.array(q[0])))

    vals = [signed(u) for u in ua]
    hits = []
    for i in range(len(ua) - 1):
        f0, f1 = vals[i][0], vals[i + 1][0]
        if f0 == 0.0:                         # a sample exactly on the surface is the crossing
            if vals[i][1] <= 10 * tol and not any(abs(ua[i] - h) < 1e-9 for h in hits):
                hits.append(float(ua[i]))
            continue
        if f1 != 0.0 and f0 * f1 < 0:
            lo, hi, flo = ua[i], ua[i + 1], f0
            for _ in range(60):
                mid = 0.5 * (lo + hi)
                fm = signed(mid)[0]
                if (fm < 0) == (flo < 0):
                    lo, flo = mid, fm
                else:
                    hi = mid
            u = 0.5 * (lo + hi)
            if signed(u)[1] <= 10 * tol and not any(abs(u - h) < 1e-9 for h in hits):
                hits.append(float(u))
    return hits


def trimmed_surface_hits(A, ob, tol=1e-5):
    """Parameters on curve A where it passes through the surface object ob; a trimmed surface counts only
    inside its trim (crossings in the trimmed-away region are dropped)."""
    import json
    from . import surface_tuple
    S = surface_tuple(ob, world=True)
    hits = curve_surface_hits(A, S, tol)
    if "sc_trim" not in ob or not hits:
        return hits
    from .importing import _inside
    loops = [[tuple(p[:2]) for p in lp] for lp in json.loads(ob["sc_trim"])["loops"]]
    sc = _sc()
    keep = []
    for u in hits:
        su, sv, _d = sc.surface_closest(S, tuple(sc.curve_eval(A, float(u), 0)[0]))
        if _inside((su, sv), loops):
            keep.append(u)
    return keep


def curve_plane_hits(A, origin, normal):
    sc = _sc()
    o, n = np.asarray(origin, dtype=np.float64), np.asarray(normal, dtype=np.float64)
    ua, pa = _samples(A)
    f = lambda u: float(np.dot(np.array(sc.curve_eval(A, float(u), 0)[0]) - o, n))
    vals = (pa - o) @ n
    hits = []
    for i in range(len(ua)):
        if vals[i] == 0.0:                    # a sample exactly on the plane is the crossing
            if not any(abs(ua[i] - h) < 1e-12 for h in hits):
                hits.append(float(ua[i]))
            continue
        if i + 1 < len(ua) and vals[i + 1] != 0.0 and vals[i] * vals[i + 1] < 0:
            lo, hi, flo = ua[i], ua[i + 1], vals[i]
            for _ in range(60):
                mid = 0.5 * (lo + hi)
                fm = f(mid)
                if (fm < 0) == (flo < 0):
                    lo, flo = mid, fm
                else:
                    hi = mid
            hits.append(float(0.5 * (lo + hi)))
    return hits


def distance_at(A, u):
    """The arc length from the start to the parameter u."""
    sc = _sc()
    a, _b = _domain(A)
    xg, wg = np.polynomial.legendre.leggauss(16)
    cuts = [a, *sorted({float(t) for t in A[1] if a < t < u}), float(u)]
    cuts = [x + (y - x) * i / 4 for x, y in zip(cuts, cuts[1:]) for i in range(4)] + [float(u)]
    return sum(0.5 * (y - x) * sum(w * float(np.linalg.norm(sc.curve_eval(A, float(0.5 * (x + y) + 0.5 * (y - x) * g), 1)[1])) for g, w in zip(xg, wg))
               for x, y in zip(cuts, cuts[1:]))


def param_at_distance(A, dist):
    """Actual parameter at an arc length from the start (None at or beyond the ends)."""
    sc = _sc()
    us, pts = _samples(A, 64)
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    if dist <= 0 or dist >= cum[-1]:
        return None
    xg, wg = np.polynomial.legendre.leggauss(16)

    def arc(u0, u1):                                 # Gauss-Legendre integral of |C'(u)|
        h, m = 0.5 * (u1 - u0), 0.5 * (u1 + u0)
        return h * sum(w * float(np.linalg.norm(sc.curve_eval(A, float(m + h * x), 1)[1])) for x, w in zip(xg, wg))

    cum = np.concatenate([[0.0], np.cumsum([arc(us[j], us[j + 1]) for j in range(len(us) - 1)])])
    if dist >= cum[-1]:
        return None
    i = max(int(np.searchsorted(cum, dist)) - 1, 0)

    def length(u):
        return cum[i] + arc(us[i], u)

    lo, hi = us[i], us[i + 1]
    for _ in range(50):
        mid = 0.5 * (lo + hi)
        if length(mid) < dist:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def split_many(crv, params):
    """Pieces of the curve cut at the actual parameters (in order)."""
    sc = _sc()
    a, b = _domain(crv)
    eps = 1e-9 * max(b - a, 1e-300)
    cuts = sorted(u for u in params if a + eps < u < b - eps)
    pts = [tuple(sc.curve_eval(crv, float(u), 0)[0]) for u in cuts]
    pieces, rest, lo = [], crv, a
    for u0, p in zip(cuts, pts):
        u, _q = sc.curve_closest(rest, p)
        t = _norm_param(rest, u)
        if not 1e-9 < t < 1 - 1e-9:
            continue
        left, rest = sc.curve_split(rest, t)
        pieces.append(_shift_knots(left, u0 - lo))
        lo = u0
    pieces.append(_shift_knots(rest, b - lo))
    return pieces


def _shift_knots(crv, width):
    """The piece's knots as Alias gives them: the original parameters, shifted to start at 0 (the piece's
    knots mapped linearly onto 0 .. width)."""
    return _map_knots(crv, 0.0, width)


def _map_knots(crv, a, b):
    """The curve with its knots mapped linearly onto the domain a .. b (shape unchanged)."""
    d, kn, P, W = crv
    k0, k1 = kn[d], kn[len(kn) - d - 1]
    if not k1 > k0 or not b > a:
        return crv
    s = (b - a) / (k1 - k0)
    return (d, [a + (x - k0) * s for x in kn], P, W)


def kept_piece(pieces, where):
    """Curve Section's Trim: which piece stays: the one that was picked (at the point where), else the longest."""
    if where is None:
        return max(range(len(pieces)), key=lambda i: _length(pieces[i]))
    return min(range(len(pieces)), key=lambda i: float(np.linalg.norm(np.array(_sc().curve_closest(pieces[i], tuple(where))[1]) - np.array(where))))


class SURFCORE_OT_curve_section(_Edit, bpy.types.Operator):
    """Curve Section: cut (Trim), split (Segment) or slice the picked curves where they cross
    another curve, a surface or the construction plane, or at a parameter or a distance.
    Pick the curves (for Trim on the part to keep), then the curve or surface to section with"""
    bl_idname = "surfcore.curve_section"
    bl_label = "Curve Section"
    mode: EnumProperty(name="Sectioning Mode", items=[
        ("TRIM", "Trim", "Delete the part beyond the section; keep the part you picked"),
        ("SEGMENT", "Segment", "Split the curves at the sections"),
        ("SLICE", "Slice", "Create geometry at the sections")], default="TRIM")
    slice_type: EnumProperty(name="Slice Creation Mode", items=[
        ("CURVE", "Create Curve", "A curve through the section points, in pick order"),
        ("EDIT_POINTS", "Insert Edit Points", "Knots at the section points (the shape stays)"),
        ("POINTS", "Insert Points", "Construction points at the section points")], default="CURVE")
    criterion: EnumProperty(name="Sectioning Criterion", items=[
        ("GEOMETRY", "Geometry", "Where the curves cross the last picked curve or surface (or the construction plane)"),
        ("PARAMETER", "Parameter", "At a parameter value of each curve"),
        ("DISTANCE", "Distance", "At a distance from each curve's start")], default="GEOMETRY")
    parameter: FloatProperty(name="Parameter", default=0.5, min=0.0, max=1.0,
                             description="Where along the curve's parameter range, 0 at the start, 1 at the end "
                                         "(Alias 2027.1 cuts at the middle, 0.5, and has no value to type)")
    distance: FloatProperty(name="Distance", default=0.0, min=0.0, unit='LENGTH',
                            description="Arc length from the start of each curve; 0: the middle of the parameter "
                                        "range (Alias 2027.1's Distance cuts there unless its marker is dragged)")
    sc_places: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})        # where the markers in the view were dragged to
    exact: BoolProperty(name="Exact 3D intersections", default=False,
                        description="Curves must meet in 3D, a surface cuts where the curve passes through it "
                                    "(Alias: perspective views); off: crossings as seen in the view, a surface by "
                                    "the isoparm or edge clicked on it (Alias: orthographic views)")
    sc_view: VIEW_PROP

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "mode")
        if self.mode == "SLICE":
            lay.prop(self, "slice_type")
        lay.prop(self, "criterion")
        if self.criterion == "PARAMETER":
            lay.prop(self, "parameter")
        elif self.criterion == "DISTANCE":
            lay.prop(self, "distance")
        else:
            lay.prop(self, "exact")

    def _places(self):
        """{curve: fraction of its parameter range}: where the markers were dragged to, unless the option was changed since."""
        if not self.sc_places or self.criterion == "GEOMETRY":
            return {}
        import json
        d = json.loads(self.sc_places)
        same = d["criterion"] == self.criterion and abs(d["value"] - (self.parameter if self.criterion == "PARAMETER" else self.distance)) < 1e-9 * max(1.0, abs(d["value"]))
        return d["at"] if same else {}

    def _inputs(self, context):
        from . import is_surface
        from .curves import is_sc_curve
        from .surftools import _pick_order
        sel = [o for o in context.selected_objects if not o.get("sc_display") and (is_sc_curve(o) or is_surface(o))]
        order = {n: i for i, n in enumerate(_pick_order)}
        sel.sort(key=lambda o: order.get(o.name, -1))
        return sel

    def execute(self, context):
        from . import is_surface, surface_tuple
        from .evaluate import cplane
        from .surftools import _pick_where
        sel = self._inputs(context)
        rv3d = getattr(context, "region_data", None)
        if not any(tuple(self.sc_view)) and rv3d is not None:
            self.exact = bool(rv3d.is_perspective)        # first run: as Alias, exact only in perspective views
        view = view_axis(self, context)
        tool = None
        targets = sel
        if self.criterion == "GEOMETRY":
            if len(sel) >= 2:
                tool, targets = sel[-1], sel[:-1]
            elif cplane(context.scene) is None:
                self.report({'INFO'}, "Curve Section: pick the curves, then the curve or surface to section "
                                      "with (or set a construction plane)")
                return {'CANCELLED'}
        targets = [o for o in targets if not is_surface(o)]
        if not targets:
            self.report({'INFO'}, "Curve Section: pick the curves to section")
            return {'CANCELLED'}
        tol = max(float(getattr(context.scene, "surfcore_tol_position", 1e-5)), 1e-9)
        sc = _sc()
        cuts, places = {}, self._places()
        for o in targets:
            A = world(o)
            if o.name in places:
                us = [_at(A, places[o.name])]
            elif self.criterion == "PARAMETER":         # a fraction of the parameter range (Alias: the middle)
                a, b = _domain(A)
                us = [a + self.parameter * (b - a)] if 0.0 < self.parameter < 1.0 else []
            elif self.criterion == "DISTANCE":
                if self.distance <= 0.0:                # Alias' default: the marker at the parameter middle
                    a, b = _domain(A)
                    us = [0.5 * (a + b)]
                else:
                    u = param_at_distance(A, self.distance)
                    us = [] if u is None else [u]
            elif tool is None:
                o_, n_ = cplane(context.scene)
                us = curve_plane_hits(A, o_, n_)
            elif is_surface(tool):
                at = _pick_where.get(tool.name)
                if not self.exact and at is not None:
                    # Alias (orthographic views): the isoparm or edge clicked on the surface, crossed as seen
                    us = surface_isoparm_hits(A, tool, at, view, tol)
                else:                                   # perspective: the 3D intersection, inside the trim
                    us = trimmed_surface_hits(A, tool, tol)
            else:
                us = curve_curve_hits(A, world(tool), None if self.exact else view, tol)
            cuts[o.name] = (A, us)
        n_cut = sum(len(v[1]) for v in cuts.values())
        if not n_cut:
            self.report({'INFO'}, "Curve Section: no sections found")
            return {'CANCELLED'}
        made, old = [], {n: (A, _pick_where.get(n)) for n, (A, us) in cuts.items() if us}
        if self.mode == "SLICE":
            pts = [tuple(sc.curve_eval(cuts[o.name][0], float(u), 0)[0]) for o in targets for u in cuts[o.name][1]]
            if self.slice_type == "CURVE":
                if len(pts) < 2:
                    self.report({'INFO'}, "Curve Section: one section point only, no curve")
                    return {'CANCELLED'}
                deg = max(cuts[o.name][0][0] for o in targets if cuts[o.name][1])   # Alias: the sliced curves' degree
                made.append(new_curve(context, "crvSection", fair_interp(pts, deg), targets[0]))
            elif self.slice_type == "EDIT_POINTS":
                for o in targets:
                    A, us = cuts[o.name]
                    crv = A
                    for u in us:
                        uu, _q = sc.curve_closest(crv, tuple(sc.curve_eval(A, float(u), 0)[0]))
                        t = _norm_param(crv, uu)
                        if 1e-9 < t < 1 - 1e-9:
                            crv = sc.curve_insert_knot(crv, t)
                    replace_curve(o, _map_knots(crv, *_domain(A)))     # Alias: the knots keep their values
                    made.append(o)
            else:                                   # Alias: curve points, which stay on their curve
                import json
                from .measure import CURVE_POINT_KEY
                from .units import mm_per_unit
                for o in targets:
                    A, us = cuts[o.name]
                    for u in us:
                        e = bpy.data.objects.new("point", None)
                        e.empty_display_type = 'SPHERE'
                        e.empty_display_size = 2.0 / mm_per_unit(context.scene)      # 2 mm
                        e.location = tuple(sc.curve_eval(A, float(u), 0)[0])
                        e["sc_construction"] = "POINT"
                        e[CURVE_POINT_KEY] = json.dumps({"obj": o.name, "u": float(u)})
                        context.collection.objects.link(e)
                        made.append(e)
        else:
            for o in targets:
                A, us = cuts[o.name]
                if not us:
                    continue
                pieces = split_many(A, us)
                if self.mode == "SEGMENT":
                    replace_curve(o, pieces[0])
                    made.append(o)
                    for pc in pieces[1:]:            # Alias: the first piece stays, the others are "CrvSection"
                        made.append(new_curve(context, "CrvSection", pc, o))
                    continue
                replace_curve(o, pieces[kept_piece(pieces, _pick_where.get(o.name))])
                made.append(o)
        if made:
            _select(context, made)
        if self.criterion != "GEOMETRY" and made:       # Alias: a marker on each curve, dragged along it
            from .curveman import note_section
            from .meshman import made as start_manipulators
            note_section(self, [(o.name, *old[o.name], _norm_param(cuts[o.name][0], cuts[o.name][1][0])) for o in targets if o.name in old], made)
            start_manipulators(self, made[0])
        what = {"TRIM": "trimmed", "SEGMENT": "segmented", "SLICE": "sliced"}[self.mode]
        self.report({'INFO'}, f"Curve Section: {len(targets)} curve(s) {what} at {n_cut} section(s)")
        return {'FINISHED'}


# --------------------------------------------------------------------------- Sort Sections

# Alias 2027.1's layers and their colours (red, green, blue, dark purple)
SECTION_LAYERS = (("X_sections", 'COLOR_01'), ("Y_sections", 'COLOR_04'), ("Z_sections", 'COLOR_05'),
                  ("Other_sections", 'COLOR_06'))
SECTION_COS = 0.99996                  # Alias: a section's normal up to 0.512 degrees off an axis counts as that axis


def section_axis(P):
    """0, 1, 2 when the CVs `P` lie in a plane square to X, Y or Z (a section at constant x, y or z), else 3, as Alias
    2027.1 (alias_check/SORT_SECTIONS_2027.md, 178 curves): by the normal of the best plane through the CVs, however flat the
    curve is; a straight line: its direction x the axis of the direction's smallest component (the first of equal ones)."""
    P = np.asarray(P, dtype=np.float64)
    _u, s, v = np.linalg.svd(P - P.mean(axis=0), full_matrices=False)
    if not s[0] > 0:
        return 3
    if len(s) < 2 or s[1] < 1e-7 * s[0]:
        d = np.abs(v[0])
        n = np.cross(v[0], np.eye(3)[int(np.argmax(d <= d.min() + 1e-7))])
        n = n / np.linalg.norm(n)
    else:
        n = v[2] if len(v) > 2 else np.cross(v[0], v[1])
    best = int(np.argmax(np.abs(n)))
    return best if abs(n[best]) > SECTION_COS else 3


def sort_sections(context, cs):
    """The curves to the layer of the axis their plane is square to; {layer: how many}."""
    from .layers import move_to_layer
    top, colls, count = context.scene.collection, {}, {}
    for o in cs:
        name, colour = SECTION_LAYERS[section_axis(world(o)[2])]
        if name not in colls:                         # Alias makes only the layers that get a curve
            c = next((x for x in top.children_recursive if x.name == name), None)
            if c is None:
                c = bpy.data.collections.get(name)
                if c is None:
                    c = bpy.data.collections.new(name)
                    c.color_tag = colour
                top.children.link(c)
            colls[name] = c
        move_to_layer([o], colls[name])
        count[name] = count.get(name, 0) + 1
    return count


class SURFCORE_OT_sort_sections(_Edit, bpy.types.Operator):
    """Sort Sections: move section curves to the layers (collections) X_sections, Y_sections, Z_sections and
    Other_sections by the axis their plane is square to"""
    bl_idname = "surfcore.sort_sections"
    bl_label = "Sort Sections"

    def execute(self, context):
        cs = self.curves(context)
        if not cs:
            return {'CANCELLED'}
        count = sort_sections(context, cs)
        _select(context, [])                              # Alias unpicks the curves
        self.report({'INFO'}, "Sort Sections: " + ", ".join(f"{n} {k}" for n, k in count.items()))
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_sort_sections, SURFCORE_OT_curve_section, SURFCORE_OT_combine_curves, SURFCORE_OT_add_points, SURFCORE_OT_break_inflections,SURFCORE_OT_curve_rebuild, SURFCORE_OT_curve_reverse, SURFCORE_OT_curve_extend, SURFCORE_OT_curve_offset,
           SURFCORE_OT_curve_planarize, SURFCORE_OT_curve_smooth, SURFCORE_OT_curve_break, SURFCORE_OT_curve_join, SURFCORE_OT_curve_break_keypoint,
           SURFCORE_OT_curve_join_keypoint, SURFCORE_OT_curve_attach,
           SURFCORE_OT_curve_duplicate, SURFCORE_OT_curve_fit, SURFCORE_OT_curve_fit_reset, SURFCORE_OT_curve_fillet, SURFCORE_OT_curve_trim,
           SURFCORE_OT_curve_insert, SURFCORE_OT_curve_close, SURFCORE_OT_curve_project_tangent,
           SURFCORE_OT_curve_align)

BUTTONS = [("surfcore.curve_rebuild", "Rebuild"), ("surfcore.curve_reverse", "Reverse"),
           ("surfcore.curve_extend", "Extend"), ("surfcore.curve_offset", "Offset"),
           ("surfcore.curve_planarize", "Planarize"), ("surfcore.curve_smooth", "Smooth"),
           ("surfcore.curve_break", "Break"), ("surfcore.curve_join", "Join"),
           ("surfcore.curve_trim", "Trim"), ("surfcore.curve_fillet", "Fillet"),
           ("surfcore.curve_fit", "Fit"), ("surfcore.curve_insert", "Insert"),
           ("surfcore.curve_duplicate", "Duplicate"), ("surfcore.curve_project_tangent", "Project Tangent")]


def draw_buttons(layout):
    grid = layout.grid_flow(columns=2, align=True)
    for op, label in BUTTONS:
        grid.operator(op, text=label)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
