# SPDX-License-Identifier: GPL-3.0-or-later
"""Object Edit > Transformer Rig Toolbox, after Alias' help (Transformer Rig, Add Flexible Targets, Add Rigid Targets, Add Free
Modifiers, Add Predefined Modifiers, Add Constraints, Add Clampers, Remove From Rig, Revert, Commit; notes/z_transformer_rig.md).

Alias' help: "Modifiers are geometry used to articulate the desired changes to the targets"; "the target geometry updates
automatically when you change the modifier geometry". Flexible targets are "surfaces, curves, or meshes whose shape can be
changed"; rigid targets "translate and/or rotate along with the modification, but keep their shape" (menu: Rigid, Rigid
Translate, X, Y or Z: translation along that world axis only). A free modifier is a curve or surface moved with Alias' usual
tools; a predefined modifier is a pair of "similarly parameterized" geometries, the targets' current state and the shape they
should take. Constraints "secure parts of the target geometry to prevent shape modifications", their continuity positional or
tangential ("the default is tangential"). Modifiers and constraints are sampled; "eight tangent constraint points" sit at the
corners of "a box twice the rig's bounding box size". Clampers are hints for the region that must not change.

Here the rig is an Empty ("Transformer Rig", key sc_transformer) that keeps the targets' shapes before the rig and the modifiers'
and constraints' shapes when added. New rigs (key rule "ALIAS2027") deform as Alias 2027.1 (alias_check/TRANSFORMER_RIG_2027.md: r^3 kernels
alone, samples by the rig's size, the curves' fit; tangential constraints and rigs
without a constraint by a factor on the warp, factor_field). Rigs made before keep Surfcore's own warp: the displacement of space is the smoothest (triharmonic, r^3 kernel, plus an affine part) field that
takes every modifier sample to where it is now, keeps constraint and clamper samples where they were (tangential constraints
and the box corners also with no change of slope), evaluated at the targets' points. Flexible targets are refitted through
their moved points (the rigs' refit, Minimum Degree / Spans of Alias' NURBS Control, defaults as Lattice Rig's); rigid targets
take the rigid motion that best fits their moved CVs (Rigid), its mean move (Rigid Translate) or that move's X, Y or Z.

Control box (scene settings surfcore_transformer_*, as Lattice Rig's; drawn in Transformer Rig's options and at the top of the
sidebar while a rig or a part of one is active; notes/d2_transformer_options.md): Auto Update (off: the targets wait for Go),
Show Original Geometry / Show All Geometry (the targets before the rig as grey lines), Mesh Output (Commit gives the surfaces as
meshes), Sampling Density (a factor on the samples per span: 1 = 4 per span of a curve, at least 32 along it, 3 per span and
at least 8 each way of a surface; Alias' default and unit are not known), Maximum Number of Samples (per modifier or
constraint here: 400; whether Alias counts per piece or in all is not known), Number of Samples and Status shown, Apply
Trim-Shrink to Output (trimmed flexible surfaces cut to their trim's uv box before the rig changes them).

Built later (notes/l2_transformer_more.md; plain geometric rules, NOT compared with Alias): the region of interest (Alias:
"the constraints delimit a region of interest (ROI). Parts of the targets that lie outside of the ROI are clamped"): control box
setting Region of Interest, off by default so that results stay as before; on, each flexible target's CVs (a mesh's vertices)
are the nodes of a graph (Greville points, grid neighbours; mesh edges), the region is what is reached from the nodes nearest
the modifiers without crossing a constraint; CVs outside keep their exact place. Scale Tangent (Alias' Warp Control; "a value
of zero gives tangent continuity"): the warp's slope at tangential constraints is Scale Tangent times the slope it has with
positional continuity there (0, the default: none, as before). Meshes as flexible or rigid targets (their vertices moved by
the warp; the rig keeps their coordinates for Revert / Remove). The right-click menus as plain menus (the Add tools' choices),
in the control box and Blender's object context menu.

NURBS Control (notes/q2_transformer_fitting.md; Alias' defaults from DefaultPrefs.json, the rule plain geometry, NOT compared with
Alias): Fitting Objective Hull Shape (Explicit) = the refit above (Boundary on: edges fitted by themselves; off: one least squares
fit) / Accurate (Adaptive) = Minimum Degree 5, spans halved where the fit is farther from the warp than Fitting Effort's tolerance;
settings of each rig (rigs saved before: Hull Shape with Boundary, as built).

Draw Modifier Sampling / Draw Clamp Visualization: dots at the samples (sampling_points) and at the targets' CVs (red clamped,
green free, as the help's dots), as last written. Show Pick Mask: rigmask.py. Stress: rigstress.py (over Alias' threshold
the targets stay as they were, a red arrow shows where).

Rigs with "rule": "ALIAS2027" (every new one) work as measured in Alias 2027.1 (alias_check/TRANSFORMER_RIG_2027.md): the warp (r^3 kernels
only), samples evenly by arc length, the region of interest and its clamp points (still_field), rigid groups (rig_field).
"""
import functools
import json
import sys

from .nametable import in_scene
from .tips import tip
import bpy
import gpu
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty
from gpu_extras.batch import batch_for_shader

KEY = "sc_transformer"
RIGID_MODES = [("RIGID", "Rigid", "Free translation and rotation"),
               ("TRANSLATE", "Rigid Translate", "Translation only, no rotation"),
               ("X", "X", "Translation along world X only"),
               ("Y", "Y", "Translation along world Y only"),
               ("Z", "Z", "Translation along world Z only")]
CONTINUITY = [("POSITION", "Positional", "The constrained parts stay where they are"),
              ("TANGENT", "Tangential", "The constrained parts stay where they are, with their tangents")]
CURVE_SAMPLES = 4             # samples per span of a curve at Sampling Density 1 (Alias' default is not known)
SURFACE_SAMPLES = 3           # per span and direction of a surface
MIN_CURVE, MIN_SURFACE = 32, 8   # at least so many intervals along a curve, along each direction of a surface
MAX_SAMPLES = 400             # Maximum Number of Samples of rigs saved before v0.449.0: per modifier or constraint, the rest dropped evenly
NEW_MAX_SAMPLES = 1000        # new rigs: Alias' default (DefaultPrefs.json TransformerRig_*)
NEW_DENSITY = 0.5             # new rigs: Alias' default (TransformerRig_Density)
RULE = "ALIAS2027"            # new rigs: Alias 2027.1's warp, sampling and curve fit (alias_check/TRANSFORMER_RIG_2027.md); rigs without
                              # the key keep the warp they were made with
ALIAS_RATE = 100.0            # Alias' samples along the longest side of the rig's box (rig_box): this times the density (all recorded rigs)
BOX_STEPS = 53                # Alias takes a curve into that box by its points at 0, 1/53 ... 52/53 of its parameters, never its end
RIGID_RATE = 1.0              # samples per cm of a rigid target, times the density (recorded: 0.995 to 1.02)
NEW_AUTO_UPDATE = False       # new rigs: Alias' default (TransformerRig_AutoRecalc 0)


def is_rig(ob):
    return ob is not None and KEY in ob


def data(ob):
    return json.loads(ob[KEY])


def _save(ob, d):
    ob[KEY] = json.dumps(d)
    _index["key"] = _index["mkey"] = None


def rigs():
    return [o for o in bpy.data.objects.values() if KEY in o]


_worked = [0]                 # session id of the rig a tool worked on last


def current(context):
    """The rig the toolbox works on: the active object if it is a rig or a part of one, else the one worked on last, else the newest
    (bpy.data.objects goes by names: its last one may be any)."""
    act = context.view_layer.objects.active
    if is_rig(act):
        return act
    found = rigs()
    if act is not None:
        for r in found:
            if act.name in parts(data(r)):
                return r
    return next((r for r in found if r.session_uid == _worked[0]), max(found, key=lambda r: r.session_uid, default=None))


def parts(d):
    """Names of every object in the rig."""
    names = set(d["flexible"]) | set(d["rigid"]) | set(d["free"]) | set(d["constraints"])
    if not as_alias(d):                        # (Alias' rule: clamp points, not objects)
        names |= set(d["clampers"])
    for a, b in d["predefined"]:
        names |= {a, b}
    return names


# --------------------------------------------------------------------------- samples

def is_point(ob):
    """A construction point: a modifier or constraint of one sample (Alias' pick mask: Point)."""
    return ob is not None and ob.get("sc_construction") == "POINT"


def _tuple(ob):
    """("S", surface), ("C", curve) or ("P", place) of a modifier or constraint, world."""
    if is_point(ob):
        return "P", [float(x) for x in ob.matrix_world.translation]
    from .latticerig import _tuple_of
    return _tuple_of(ob)


def setting(name, default, scene=None):
    """A control box setting (scene property surfcore_transformer_<name>)."""
    try:
        return getattr(scene or bpy.context.scene, "surfcore_transformer_" + name, default)
    except AttributeError:
        return default


def _before(name, default, scene=None):
    """A rig saved before v0.449.0 (no key of its own): the scene's stored control box value, else the old default."""
    try:
        v = (scene or bpy.context.scene).get("surfcore_transformer_" + name)
    except (AttributeError, TypeError):
        v = None
    return default if v is None else v


def rig_auto_update(d, scene=None):
    """Auto Update of a rig (new rigs: off, as Alias; rigs saved before v0.449.0: the scene's setting, on by default)."""
    v = d.get("auto_update")
    return bool(_before("auto_update", True, scene) if v is None else v)


def rig_max_samples(d, scene=None):
    """Maximum Number of Samples of a rig (new rigs: 1000, as Alias; rigs saved before v0.449.0: the scene's setting, 400 by default)."""
    v = d.get("max_samples")
    return int(_before("max_samples", MAX_SAMPLES, scene) if v is None else v)


def rig_density(d, scene=None):
    """Sampling Density of a rig (new rigs: 0.5, as Alias; rigs saved before: the scene's setting, 1 by default)."""
    v = d.get("density")
    return float(_before("sampling_density", 1.0, scene) if v is None else v)


def as_alias(d):
    return d.get("rule") == RULE


def auto_update(scene=None, rig=None):
    """Auto Update of `rig` (None: the current rig; with no rig: what a new rig gets)."""
    if rig is None:
        rig = _current_rig()
    return NEW_AUTO_UPDATE if rig is None else rig_auto_update(data(rig), scene)


def _thin(P, most=MAX_SAMPLES):
    if len(P) <= most:
        return P
    return P[np.linspace(0, len(P) - 1, most).round().astype(int)]


def _per_span(each, least, spans, density):
    """Samples per span: `each` per span, at least `least` in all, both times the Sampling Density."""
    up = lambda x: max(1, int(np.ceil(x - 1e-9)))
    return max(up(each * density), up(least * density / max(spans, 1)))


def _params(knots, deg, per_span):
    """Parameters per_span to a span over the curve's range, as fractions of it."""
    k = np.asarray(knots, dtype=float)
    a, b = k[deg], k[len(k) - deg - 1]
    br = np.unique(k[deg:len(k) - deg])
    t = np.concatenate([np.linspace(br[i], br[i + 1], per_span, endpoint=False) for i in range(len(br) - 1)] + [[b]])
    return (t - a) / ((b - a) or 1.0)


def samples(kind, T, fracs=None, density=1.0):
    """World points of a stored (kind, tuple) at fractions of its parameter range (None: the sampling of its own spans at
    Sampling Density `density`). Returns (points, fracs)."""
    sc = sys.modules[__package__].sc
    T = _as(kind, T)
    if kind == "P":
        return np.array([T], dtype=float), [0.0]
    if kind == "C":
        if fracs is None:
            fracs = _params(T[1], T[0], _per_span(CURVE_SAMPLES, MIN_CURVE, len(set(T[1])) - 1, density)).tolist()
        a, b = T[1][T[0]], T[1][len(T[1]) - T[0] - 1]
        P = [sc.curve_eval(T, float(a + f * (b - a)), 0)[0] for f in fracs]
        return np.array(P, dtype=float), fracs
    if fracs is None:
        fu, fv = (_params(K, d, _per_span(SURFACE_SAMPLES, MIN_SURFACE, len(set(K)) - 1, density)) for K, d in ((T[2], T[0]), (T[3], T[1])))
        fracs = [(float(u), float(v)) for u in fu for v in fv]
    a, b = T[2][T[0]], T[2][len(T[2]) - T[0] - 1]
    c, e = T[3][T[1]], T[3][len(T[3]) - T[1] - 1]
    uv = [(float(a + u * (b - a)), float(c + v * (e - c))) for u, v in fracs]
    return np.array(sc.surface_eval(T, uv)[0], dtype=float), fracs


def _box_points(name, kind, T):
    """The points by which Alias 2027.1 takes a member into the rig's box: a curve's at i / 53 of its parameters without its end, a surface
    over its whole range (alias_check/transformer_rig6 / 11 / 12 / 13_2027.json)."""
    if kind == "M":
        return _world_of(name, kind, T)
    from .conformrig import basis_matrix
    T = _as(kind, T)
    if kind == "P":
        return np.array([T], dtype=float)
    if kind == "C":
        a, b = T[1][T[0]], T[1][len(T[1]) - T[0] - 1]
        return _point(basis_matrix(T[1], T[0], a + (b - a) * np.arange(BOX_STEPS) / BOX_STEPS) @ _weighted(T[2], T[3]))
    H = _weighted(T[6], T[7]).reshape(T[4], T[5], 4)
    B = [basis_matrix(K, g, np.linspace(K[g], K[len(K) - g - 1], 28)) for K, g in ((T[2], T[0]), (T[3], T[1]))]
    return _point(np.einsum("ai,bj,ijk->abk", B[0], B[1], H)).reshape(-1, 3)


_boxes = {}             # a member's shape -> the corners of its _box_points: asked for many times in one Go, the shapes seldom change


def _box_corners(name, kind, T):
    """The lowest and the highest corner of _box_points, as two rows (none for a mesh without points)."""
    if kind in "MP":
        P = _box_points(name, kind, T)
        return np.array([P.min(axis=0), P.max(axis=0)]) if len(P) else P
    T = _as(kind, T)
    key = (kind, *(x if x is None or isinstance(x, int) else np.asarray(x, dtype=float).tobytes() for x in T))
    if key not in _boxes:
        if len(_boxes) > 2000:
            _boxes.clear()
        P = _box_points(name, kind, T)
        _boxes[key] = np.array([P.min(axis=0), P.max(axis=0)])
    return _boxes[key]


def rig_box(d):
    """(lowest, highest corner) of the box around the rig as Alias 2027.1 takes it: the targets and constraints as they were when added, the
    modifiers where they are now."""
    P = [_box_corners(n, v[0], v[1]) for key in ("flexible", "rigid", "constraints") for n, v in d[key].items()
         if n in bpy.data.objects or not (key == "rigid" or v[0] == "M")]
    for n in list(d["free"]) + [n for pair in d["predefined"] for n in pair]:
        ob = bpy.data.objects.get(n)
        if ob is not None:
            P.append(_box_corners(n, *_tuple(ob)))
        elif n in d["free"]:
            P.append(_box_corners(n, *d["free"][n][:2]))
    P = np.vstack([p for p in P if len(p)])
    return P.min(axis=0), P.max(axis=0)


def rig_size(d):
    """The longest side of the rig's box: the measure of Alias' sampling."""
    lo, hi = rig_box(d)
    return float((hi - lo).max()) or 1.0


# Alias 2027.1's samples lie evenly by arc length: along a curve; on a surface first along its longest border, then along the isoparametric
# curve across from each of these points (alias_check/transformer_rig9 / 10_2027.json: within 0.0005 mm).

@functools.lru_cache(maxsize=8)             # (16 MB each with 100 spans)
def _fine(knots, deg, least=4001):
    """(parameters, basis values there): fine even steps of every span (at least `least` in all)."""
    k = np.asarray(knots, float)
    br = np.unique(k[deg:len(k) - deg])
    m = max(least, 200 * (len(br) - 1) + 1)
    t = np.interp(np.linspace(0, len(br) - 1, m), np.arange(len(br)), br)
    n = len(k) - deg - 1
    i = np.clip(np.searchsorted(k, t, side="right") - 1, deg, n - 1)
    N = np.zeros((m, deg + 1))                     # Cox-de Boor for all of them at once
    N[:, 0] = 1.0
    for j in range(1, deg + 1):
        saved = np.zeros(m)
        for q in range(j):
            left, right = k[i + 1 - (j - q)], k[i + q + 1]
            g = N[:, q] / (right - left)           # (never of no length: the span of t lies in it)
            N[:, q] = saved + (right - t) * g
            saved = (t - left) * g
        N[:, j] = saved
    B = np.zeros((m, n))
    B[np.arange(m)[:, None], i[:, None] + np.arange(-deg, 1)] = N
    return t, B


def _weighted(P, w):
    P = np.asarray(P, float).reshape(-1, 3)
    w = np.ones(len(P)) if w is None else np.asarray(w, float)
    return np.c_[P * w[:, None], w]


def _point(Q):
    return Q[..., :3] / Q[..., 3:]


def _lengths(X):
    """The arc length up to each of a row of points."""
    return np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(X, axis=0), axis=1))]


def _even(H, knots, deg, n):
    """Parameters of n points evenly by arc length on the curve of weighted CVs H, ends included."""
    t, B = _fine(tuple(knots), deg)
    s = _lengths(_point(B @ H))
    return np.interp(np.linspace(0.0, s[-1], n), s, t) if s[-1] > 0 else np.linspace(t[0], t[-1], n)


def _borders(T):
    """(weighted CV net, [the two borders along u], [the two along v]) of a surface, borders as weighted CVs."""
    H = _weighted(T[6], T[7]).reshape(T[4], T[5], 4)
    Bu, Bv = _fine(tuple(T[2]), T[0])[1], _fine(tuple(T[3]), T[1])[1]
    return H, [np.einsum("j,ijk->ik", Bv[e], H) for e in (0, -1)], [np.einsum("i,ijk->jk", Bu[e], H) for e in (0, -1)]


def alias_lengths(kind, T):
    """The length of a curve, or of a surface's longer border along u and along v."""
    long = lambda C, K, g: float(_lengths(_point(_fine(tuple(K), g)[1] @ C))[-1])
    if kind == "C":
        return (long(_weighted(T[2], T[3]), T[1], T[0]),)
    _H, us, vs = _borders(T)
    return max(long(C, T[2], T[0]) for C in us), max(long(C, T[3], T[1]) for C in vs)


def spread(kind, T, n, way=None):
    """n points of a curve, or n[0] x n[1] of a surface (u the outer loop), as Alias spreads them; way: along which direction first and on
    which of its borders (None: the longest). Returns (points, way)."""
    from .conformrig import basis_matrix
    if kind == "C":
        H = _weighted(T[2], T[3])
        return _point(basis_matrix(T[1], T[0], _even(H, T[1], T[0], n[0])) @ H), None
    H, us, vs = _borders(T)
    K, g = (T[2], T[3]), (T[0], T[1])
    if way is None:
        L = [[float(_lengths(_point(_fine(tuple(K[i]), g[i])[1] @ C))[-1]) for C in (us, vs)[i]] for i in (0, 1)]
        i = 0 if max(L[0]) >= max(L[1]) else 1
        way = (i, 0 if L[i][0] > L[i][1] else 1)
    i, e = way
    A = H if i == 0 else np.swapaxes(H, 0, 1)
    rows = np.einsum("ai,ijk->ajk", basis_matrix(K[i], g[i], _even((us, vs)[i][e], K[i], g[i], n[i])), A)
    X = np.array([_point(basis_matrix(K[1 - i], g[1 - i], _even(r, K[1 - i], g[1 - i], n[1 - i])) @ r) for r in rows])
    return (X if i == 0 else np.swapaxes(X, 0, 1)).reshape(-1, 3), way


def alias_counts(kind, T, size, density):
    """Alias 2027.1's number of samples of a modifier or constraint, each direction, by its length L against the rig's size D: with
    r = 100 x density a curve floor(r L / D) + 1, a surface floor(r L / 2 D), at least 3."""
    r = ALIAS_RATE * density / size
    if kind == "C":
        return (max(3, int(r * alias_lengths(kind, T)[0] + 1e-9) + 1),)
    return tuple(max(3, int(r * L / 2 + 1e-9)) for L in alias_lengths(kind, T))


def rigid_samples(kind, T, P, density):
    """The samples of a rigid target as Alias 2027.1: one per 10 mm / density along a curve, half as many each way on a surface, at least
    3 (P: a mesh's vertices, which are taken themselves)."""
    from .units import mm_per_unit
    if kind == "M":                             # (any 400, not every so many: those of a regular grid can lie in one row)
        return P if len(P) <= MAX_SAMPLES else P[np.sort(np.random.default_rng(3).permutation(len(P))[:MAX_SAMPLES])]
    T = _as(kind, T)
    r = RIGID_RATE * density * mm_per_unit(bpy.context.scene) / 10.0
    L = alias_lengths(kind, T)
    return spread(kind, T, (max(3, int(r * L[0] + 1e-9) + 1),) if kind == "C" else tuple(max(3, int(r * v / 2 + 1e-9)) for v in L))[0]


def rigid_sets(d, density, most):
    """{name: samples} of the rig's rigid targets that still exist. Together no more than `most` (Alias has no such limit: a 4 m plate would
    take 10000): their density is lowered until they are."""
    there = {n: (v[0], v[1], _world_of(n, v[0], v[1])) for n, v in d["rigid"].items() if n in bpy.data.objects}
    for _try in range(12):
        out = {n: rigid_samples(*v, density) for n, v in there.items()}
        total = sum(map(len, out.values()))
        if total <= most:
            break
        density *= 0.95 * (most / total) ** 0.5
    return out


def piece_samples(d, kind, T, density, size=None):
    """(points, how) of a modifier or constraint of rig d by the rig's own rule; how: for same_samples()."""
    if kind == "P" or not as_alias(d):
        return samples(kind, T, density=density)
    T = _as(kind, T)
    n = alias_counts(kind, T, rig_size(d) if size is None else size, density)
    P, way = spread(kind, T, n)
    return P, (n, way)


def same_samples(d, kind, T, how):
    """The points of another shape of a modifier that belong to piece_samples' points of its first shape."""
    return spread(kind, _as(kind, T), *how)[0] if as_alias(d) and kind != "P" else samples(kind, T, how)[0]


def _as(kind, T):
    if kind == "P":
        return tuple(map(float, T))
    from .latticerig import _as_tuple
    return _as_tuple(kind, T)


def _points_of(ob):
    """Samples of any object: curves and surfaces sampled, other objects their location."""
    from .rigs import _targets
    if _targets([ob]):
        kind, T = _tuple(ob)
        return samples(kind, T)[0]
    return np.array([ob.matrix_world.translation], dtype=float)


# --------------------------------------------------------------------------- meshes as targets

def is_mesh_target(ob):
    """A plain Blender mesh (Alias' flexible targets are "surfaces, curves, or meshes"): not a surface, curve, display, lattice
    or construction object."""
    return (ob is not None and ob.type == 'MESH' and not ob.get("sc_display") and len(ob.data.vertices) > 0
            and not any(k in ob for k in ("sc_surface", "sc_curve", "sc_lattice", "sc_construction", KEY)))


def _target_tuple(ob):
    """What the rig keeps of a target: (kind, tuple) of a surface or curve; ("M", the vertices in the mesh's own space)."""
    if is_mesh_target(ob):
        from .meshcore import positions
        return ["M", positions(ob.data).tolist()]
    return _tuple(ob)


def _world_of(name, kind, T):
    """World points of a kept target: the CVs; a mesh's vertices through its object's matrix now."""
    if kind == "M":
        o = bpy.data.objects.get(name)
        P = np.array(T, dtype=float).reshape(-1, 3)
        if o is None:
            return P
        from .meshcore import world
        return world(o, P)
    return np.array(T[6] if kind == "S" else T[2], dtype=float)


def _put(o, kind, T, P=None, keep=None):
    """A target written: its kept shape (P None), or the world points P; keep: a mask of points that stay exactly as kept."""
    from .latticerig import _write_tuple
    if kind != "M":
        T = _as(kind, T)
        if P is not None and keep is not None and keep.any():
            P = np.where(keep[:, None], np.array(T[6] if kind == "S" else T[2], dtype=float), P)
        if P is not None and keep is not None and len(keep) == len(P):
            _clamp_view[o.name] = (np.array(P, dtype=float), np.array(keep, bool))
        _write_tuple(o, kind, T, P)
        return
    from .meshcore import to_local
    L = np.array(T, dtype=float).reshape(-1, 3)
    if P is not None:
        move = np.ones(len(L), bool) if keep is None else ~keep
        if len(P) == len(L) and move.any():
            L[move] = to_local(o, np.asarray(P, float)[move])
        if keep is not None and len(keep) == len(P):
            _clamp_view[o.name] = (np.asarray(P, float), np.array(keep, bool))
    if len(o.data.vertices) == len(L):
        o.data.vertices.foreach_set("co", L.astype(np.float32).ravel())
        o.data.update()


# --------------------------------------------------------------------------- region of interest

def _segment_distance(A0, A1, B0, B1, chunk=200000):
    """The least distance from each segment A0[i]-A1[i] to any segment B0[j]-B1[j] (clamped closest points, Ericson)."""
    A0, A1, B0, B1 = (np.asarray(x, float).reshape(-1, 3) for x in (A0, A1, B0, B1))
    out = np.full(len(A0), np.inf)
    if not len(B0) or not len(A0):
        return out
    d2, step = B1 - B0, max(1, chunk // len(B0))
    e = np.maximum(np.einsum("ij,ij->i", d2, d2), 1e-300)
    for s0 in range(0, len(A0), step):
        p1, d1 = A0[s0:s0 + step, None, :], (A1 - A0)[s0:s0 + step, None, :]
        r = p1 - B0[None]
        a = np.maximum(np.einsum("ijk,ijk->ij", d1, d1), 1e-300)
        b, c, f = np.einsum("ijk,jk->ij", d1, d2), np.einsum("ijk,ijk->ij", d1, r), np.einsum("jk,ijk->ij", d2, r)
        den = a * e - b * b
        with np.errstate(invalid="ignore", divide="ignore"):
            s = np.where(den > 1e-12 * a * e, np.clip((b * f - c * e) / den, 0, 1), 0.0)
            t = (b * s + f) / e
            s = np.where(t < 0, np.clip(-c / a, 0, 1), np.where(t > 1, np.clip((b - c) / a, 0, 1), s))
        t = np.clip(t, 0, 1)
        gap = p1 + d1 * s[..., None] - (B0[None] + d2[None] * t[..., None])
        out[s0:s0 + step] = np.linalg.norm(gap, axis=2).min(axis=1)
    return out


def region(nodes, edges, paths, walls, seeds, tol):
    """The region of interest on one target: nodes (n, 3), edges (m, 2) between them, paths (m, k, 3) the target between the
    two nodes of each edge, walls (segments (A, B) of the constraints), seeds (node indices nearest the modifiers). Nodes within
    tol of a constraint are on its wall: reached, but nothing is reached through them; an edge whose path comes within tol of a
    constraint is crossed by it. The region: the nodes reached from the seeds. A boolean per node."""
    n = len(nodes)
    inside = np.zeros(n, bool)
    if not len(walls[0]):
        inside[:] = True
        return inside
    wall = _segment_distance(nodes, nodes, *walls) < tol
    edges = np.asarray(edges, int).reshape(-1, 2)
    open_ = ~(wall[edges[:, 0]] | wall[edges[:, 1]])
    paths = np.asarray(paths, float)
    if open_.any() and paths.shape[1] > 1:
        P = paths[open_]
        d = _segment_distance(P[:, :-1].reshape(-1, 3), P[:, 1:].reshape(-1, 3), *walls).reshape(len(P), -1).min(axis=1)
        crossed = np.zeros(len(edges), bool)
        crossed[np.flatnonzero(open_)[d < tol]] = True
    else:
        crossed = np.zeros(len(edges), bool)
    nb = [[] for _ in range(n)]
    for (a, b), x in zip(edges.tolist(), crossed.tolist()):
        if not x:
            nb[a].append(b)
            nb[b].append(a)
    todo = [int(s) for s in set(np.asarray(seeds, int).tolist())]
    inside[todo] = True
    while todo:
        i = todo.pop()
        if wall[i]:
            continue
        for j in nb[i]:
            if not inside[j]:
                inside[j] = True
                todo.append(j)
    return inside


def _wall_segments(d, density, most):
    """The constraints as segments: a curve's samples in a row, a surface's samples along both directions."""
    A, B = [], []
    for kind, T, _cont in d["constraints"].values():
        if kind == "P":                           # (no wall)
            continue
        P, fr = piece_samples(d, kind, T, density)
        P = _thin(P, most) if kind == "C" else P
        if kind == "C":
            A.append(P[:-1])
            B.append(P[1:])
            continue
        nu = len({u for u, _v in fr})
        G = P.reshape(nu, -1, 3)
        A += [G[:-1].reshape(-1, 3), G[:, :-1].reshape(-1, 3)]
        B += [G[1:].reshape(-1, 3), G[:, 1:].reshape(-1, 3)]
    if not A:
        return np.zeros((0, 3)), np.zeros((0, 3))
    return np.vstack(A), np.vstack(B)


def _modifier_points(d, density):
    """Where the modifiers were: the free modifiers when added, the first shape of each predefined pair."""
    out = [piece_samples(d, kind, T, density)[0] for kind, T in d["free"].values()]
    for a, _b in d["predefined"]:
        oa = bpy.data.objects.get(a)
        if oa is not None:
            out.append(piece_samples(d, *_tuple(oa), density)[0])
    return np.vstack(out) if out else np.zeros((0, 3))


def _graph(kind, T, ob=None, steps=4):
    """(nodes, edges, paths) of a target for region(): a curve's or surface's Greville points (one per CV, in the CVs' order) with
    the target between neighbours; a mesh's vertices (world) and edges."""
    if kind == "M":
        me = ob.data
        E = np.empty(2 * len(me.edges), np.int32)
        me.edges.foreach_get("vertices", E)
        E = E.reshape(-1, 2).astype(int)
        V = _world_of(ob.name, "M", T)
        return V, E, np.stack([V[E[:, 0]], V[E[:, 1]]], axis=1)
    from .conformrig import greville
    sc = sys.modules[__package__].sc
    f = np.linspace(0.0, 1.0, steps + 1)
    if kind == "C":
        g = greville(T[1], T[0])
        nodes = np.array([sc.curve_eval(T, float(t), 0)[0] for t in g], dtype=float)
        E = np.array([(i, i + 1) for i in range(len(g) - 1)], int).reshape(-1, 2)
        paths = np.array([[sc.curve_eval(T, float(g[i] + s * (g[i + 1] - g[i])), 0)[0] for s in f] for i in range(len(g) - 1)], float)
        return nodes, E, paths.reshape(-1, steps + 1, 3)
    gu, gv = greville(T[2], T[0]), greville(T[3], T[1])
    nu, nv = len(gu), len(gv)
    nodes = np.array(sc.surface_eval(T, [(float(u), float(v)) for u in gu for v in gv])[0], dtype=float)
    E, uv = [], []
    for i in range(nu):
        for j in range(nv):
            if i + 1 < nu:
                E.append((i * nv + j, (i + 1) * nv + j))
                uv += [(float(gu[i] + s * (gu[i + 1] - gu[i])), float(gv[j])) for s in f]
            if j + 1 < nv:
                E.append((i * nv + j, i * nv + j + 1))
                uv += [(float(gu[i]), float(gv[j] + s * (gv[j + 1] - gv[j]))) for s in f]
    paths = np.array(sc.surface_eval(T, uv)[0], dtype=float).reshape(-1, steps + 1, 3) if uv else np.zeros((0, steps + 1, 3))
    return nodes, np.array(E, int).reshape(-1, 2), paths


def still_field(d, density=None, most=None):
    """Alias 2027.1's region of interest: a function giving a mask of points that keep their place. A field over space, 1 at the modifiers'
    samples (where they were), 0 at the constraints', -1 at the clamp points, between them by |r| kernels: the points where it is negative
    (alias_check/TRANSFORMER_RIG_2027.md). None: no region."""
    M = _modifier_points(d, rig_density(d) if density is None else density) if d.get("roi", False) and d["constraints"] else ()
    if not len(M):
        return None
    density, most = rig_density(d) if density is None else density, rig_max_samples(d) if most is None else most
    walls = [_thin(piece_samples(d, c[0], c[1], density)[0], most) for c in d["constraints"].values()]
    clamps = [np.array(P, dtype=float).reshape(-1, 3) for P in d["clampers"].values()]
    X = np.vstack(clamps + walls + [_thin(M, most)])
    v = np.zeros((len(X), 1))
    nc = sum(map(len, clamps))
    v[:nc], v[nc + sum(map(len, walls)):] = -1.0, 1.0
    X, v = _dedupe(X, v, 1e-7 * rig_size(d))
    a = _solve_symmetric(np.linalg.norm(X[:, None] - X[None], axis=2), v)[:, 0]

    def still(P):
        P = np.asarray(P, float).reshape(-1, 3)
        return np.linalg.norm(P[:, None] - X[None], axis=2) @ a < -1e-9
    return still


def outside(d, kind, T, ob=None, density=None, most=None):
    """Region of Interest: a mask of the target's CVs (a mesh's vertices) outside the region, which keep their place."""
    if as_alias(d):
        nodes = _world_of(ob.name, "M", T) if kind == "M" else _graph(kind, _as(kind, T))[0]
        still = still_field(d, density, most)
        return np.zeros(len(nodes), bool) if still is None else still(nodes)
    density = rig_density(d) if density is None else density
    most = rig_max_samples(d) if most is None else most
    walls = _wall_segments(d, density, most)
    nodes, E, paths = _graph(kind, T, ob)
    if not len(walls[0]):
        return np.zeros(len(nodes), bool)
    M = _modifier_points(d, density)
    if not len(M):
        return np.zeros(len(nodes), bool)
    seeds = [int(np.argmin(np.linalg.norm(nodes - p, axis=1))) for p in M]
    every = np.vstack([nodes, M, walls[0], walls[1]])
    tol = 1e-3 * float(np.linalg.norm(every.max(axis=0) - every.min(axis=0)) or 1.0)
    return ~region(nodes, E, paths, walls, seeds, tol)


def outside_points(d, X):
    """Region of Interest along a curve given by points in a row: a mask of the points outside the region (rigs before Alias' rule)."""
    walls = _wall_segments(d, rig_density(d), rig_max_samples(d))
    M = _modifier_points(d, rig_density(d))
    if not len(walls[0]) or not len(M):
        return np.zeros(len(X), bool)
    every = np.vstack([X, M, walls[0], walls[1]])
    tol = 1e-3 * float(np.linalg.norm(every.max(axis=0) - every.min(axis=0)) or 1.0)
    E = np.array([(i, i + 1) for i in range(len(X) - 1)], int)
    seeds = [int(np.argmin(np.linalg.norm(X - p, axis=1))) for p in M]
    return ~region(X, E, np.stack([X[:-1], X[1:]], axis=1), walls, seeds, tol)


# --------------------------------------------------------------------------- the warp

def _dedupe(X, D, eps):
    """Value samples closer than eps to an earlier one dropped (the first wins: constraints come first)."""
    keep = []
    for i, x in enumerate(X):
        if not keep or np.min(np.linalg.norm(X[keep] - x, axis=1)) > eps:
            keep.append(i)
    return X[keep], D[keep]


def _solve_symmetric(A, rhs, rcond=1e-12):
    """A x = rhs for the warp's symmetric matrix; where it is (nearly) singular, as with everything in one plane, the smallest x (eigenvalues
    below rcond of the largest left out). Not numpy's lstsq: the SVD of the numpy in Blender 5.2 (2.3.4) gives nan, an error or wrong
    numbers for some of these matrices (finite, condition 1e10), another numpy solves the same ones. ValueError when nothing solves it."""
    most = max(float(np.abs(rhs).max(initial=0.0)), 1e-300)
    good = lambda x: bool(np.isfinite(x).all()) and float(np.abs(A @ x - rhs).max(initial=0.0)) <= 1e-7 * most
    probe = np.where(np.random.default_rng(1).random((len(A), 4)) < 0.5, -1.0, 1.0)       # how far A^-1 stretches: its condition
    try:
        x = np.linalg.solve(A, np.c_[rhs, probe])
        stretch = float(np.abs(x[:, rhs.shape[1]:]).max()) * float(np.abs(A).sum(axis=1).max())
        if stretch * rcond < 1.0 and good(x[:, :rhs.shape[1]]):
            return x[:, :rhs.shape[1]]
    except np.linalg.LinAlgError:
        pass
    try:
        w, V = np.linalg.eigh(A)
        keep = np.abs(w) > rcond * np.abs(w).max()
        x = V[:, keep] @ ((V[:, keep].T @ rhs) / w[keep][:, None])
        if np.isfinite(x).all():
            return x
    except np.linalg.LinAlgError:
        pass
    raise ValueError("the samples of the modifiers and constraints give no warp")


def solve_warp(C, D, G, eps=1e-9, J=None, affine=True):
    """The smoothest displacement field (r^3 kernel, affine part) with value D at the points C and no change of slope at the
    points G (Hermite conditions; J: else these slopes, (m, 3, 3) with J[j, l] the change along axis l). affine False: the kernels alone, as
    Alias 2027.1. Returns the field as a function of an (n, 3) array."""
    C, D = _dedupe(np.asarray(C, float).reshape(-1, 3), np.asarray(D, float).reshape(-1, 3), eps)
    G = np.asarray(G, float).reshape(-1, 3)
    n, m = len(C), len(G)
    N = n + 3 * m + (4 if affine else 0)
    A = np.zeros((N, N))
    dCC = C[:, None, :] - C[None, :, :]
    A[:n, :n] = np.linalg.norm(dCC, axis=2) ** 3
    if m:
        dCG = C[:, None, :] - G[None, :, :]                        # value at C_i of the slope basis at G_j along l
        r = np.linalg.norm(dCG, axis=2)
        B = (-3.0 * r[:, :, None] * dCG).reshape(n, 3 * m)
        A[:n, n:n + 3 * m] = B
        A[n:n + 3 * m, :n] = B.T
        dGG = G[:, None, :] - G[None, :, :]
        r = np.linalg.norm(dGG, axis=2)
        with np.errstate(invalid="ignore", divide="ignore"):
            outer = np.where(r[:, :, None, None] > 0, dGG[:, :, :, None] * dGG[:, :, None, :] / r[:, :, None, None], 0.0)
        H = -3.0 * (r[:, :, None, None] * np.eye(3) + outer)          # slope k at G_i of the slope basis at G_j along l
        A[n:n + 3 * m, n:n + 3 * m] = H.transpose(0, 2, 1, 3).reshape(3 * m, 3 * m)
    if affine:
        P = np.zeros((n + 3 * m, 4))
        P[:n, :3], P[:n, 3] = C, 1.0
        for k in range(3):
            P[n + k:n + 3 * m:3, k] = 1.0
        A[:n + 3 * m, n + 3 * m:] = P
        A[n + 3 * m:, :n + 3 * m] = P.T
    rhs = np.zeros((N, 3))
    rhs[:n] = D
    if J is not None and m:
        rhs[n:n + 3 * m] = np.asarray(J, float).reshape(3 * m, 3)
    sol = _solve_symmetric(A, rhs)
    a, b, aff = sol[:n], sol[n:n + 3 * m].reshape(m, 3, 3), sol[n + 3 * m:]

    def field(X):
        X = np.asarray(X, float).reshape(-1, 3)
        out = np.linalg.norm(X[:, None, :] - C[None], axis=2) ** 3 @ a
        if m:
            dXG = X[:, None, :] - G[None]
            r = np.linalg.norm(dXG, axis=2)
            out += -3.0 * np.einsum("km,kml,mlc->kc", r, dXG, b)
        return out + X @ aff[:3] + aff[3] if affine else out
    return field


def box_corners(P):
    """The corners of a box twice the size of the points' bounding box, about its middle (Alias' eight tangent points)."""
    lo, hi = P.min(axis=0), P.max(axis=0)
    mid, half = (lo + hi) / 2, (hi - lo)              # half the doubled box: the box's whole size
    return np.array([mid + half * (2 * np.array(s) - 1) for s in np.ndindex(2, 2, 2)])


def factor_field(Z, one):
    """Alias 2027.1's factor on the warp where something holds the tangents: |r| kernels, 0 at the points Z (samples of Tangential constraints;
    without a constraint the corners of the box twice the rig's size), 1 at the points `one` (all other samples)."""
    X, v = _dedupe(np.vstack([Z, one]), np.r_[np.zeros(len(Z)), np.ones(len(one))][:, None], 1e-7 * (float(np.ptp(np.vstack([Z, one]), axis=0).max()) or 1.0))
    a = _solve_symmetric(np.linalg.norm(X[:, None] - X[None], axis=2), v)[:, 0]
    return lambda P: np.linalg.norm(np.asarray(P, float).reshape(-1, 3)[:, None] - X[None], axis=2) @ a


def rig_field(d, density=None, most=None, scale=None):
    """The rig's displacement field now: (field, number of samples), or (None, 0) without modifiers. density, most, scale:
    Sampling Density, Maximum Number of Samples and Scale Tangent (None: the scene's settings)."""
    density = rig_density(d) if density is None else density
    most = rig_max_samples(d) if most is None else most
    vals_c, vals_d, slopes, every = [], [], [], []
    for name, (kind, T, cont) in d["constraints"].items():
        P = _thin(piece_samples(d, kind, T, density)[0], most)
        vals_c.append(P)
        vals_d.append(np.zeros_like(P))
        if cont == "TANGENT":
            slopes.append(P)
        every.append(P)
    for name, P in d["clampers"].items() if not as_alias(d) else ():      # (Alias: they only draw the region of interest, still_field)
        P = np.array(P, dtype=float).reshape(-1, 3)
        vals_c.append(P)
        vals_d.append(np.zeros_like(P))
        every.append(P)
    moved = 0
    for name, (kind, T) in d["free"].items():
        ob = bpy.data.objects.get(name)
        P0, fr = piece_samples(d, kind, T, density)
        if ob is None:
            continue
        k2, T2 = _tuple(ob)
        P1 = same_samples(d, kind, T2, fr) if k2 == kind else P0
        idx = np.linspace(0, len(P0) - 1, min(len(P0), most)).round().astype(int)
        vals_c.append(P0[idx])
        vals_d.append(P1[idx] - P0[idx])
        every.append(P0)
        moved += 1
    for a, b in d["predefined"]:
        oa, ob = bpy.data.objects.get(a), bpy.data.objects.get(b)
        if oa is None or ob is None:
            continue
        (ka, Ta), (kb, Tb) = _tuple(oa), _tuple(ob)
        if ka != kb:
            continue
        P0, fr = piece_samples(d, ka, Ta, density)
        P1 = same_samples(d, kb, Tb, fr)
        idx = np.linspace(0, len(P0) - 1, min(len(P0), most)).round().astype(int)
        vals_c.append(P0[idx])
        vals_d.append(P1[idx] - P0[idx])
        every.append(P0)
        moved += 1
    if not moved:
        return None, 0
    for n, v in list(d["flexible"].items()) + list(d["rigid"].items()):
        every.append(_world_of(n, v[0], v[1]))
    if as_alias(d):
        return _alias_field(d, vals_c, vals_d, slopes, density, most, float(setting("scale_tangent", 0.0)) if scale is None else scale)
    box = box_corners(np.vstack(every))
    C, D = np.vstack(vals_c + [box]), np.vstack(vals_d + [np.zeros((8, 3))])
    G = np.vstack(slopes + [box])
    size = float(np.linalg.norm(box.max(axis=0) - box.min(axis=0))) or 1.0
    scale = float(setting("scale_tangent", 0.0)) if scale is None else scale
    J = None
    if scale and slopes:                 # Scale Tangent: the slopes at tangential constraints, scaled from the positional warp's
        T_ = np.vstack(slopes)
        free = solve_warp(C, D, box, eps=1e-7 * size)
        h = 1e-6 * size
        J = np.zeros((len(G), 3, 3))
        for l_ in range(3):
            e = np.eye(3)[l_] * h
            J[:len(T_), l_] = scale * (free(T_ + e) - free(T_ - e)) / (2 * h)
    return solve_warp(C, D, G, eps=1e-7 * size, J=J), len(C) + len(G)


def _alias_field(d, vals_c, vals_d, slopes, density, most, scale):
    """rig_field by Alias 2027.1's rule (alias_check/TRANSFORMER_RIG_2027.md): r^3 kernels alone through all samples; with a Tangential
    constraint, or none at all (then the corners of the box twice the rig's size hold still), times factor_field: two fields that are both 0 there
    leave no slope. scale: Scale Tangent, 1 the slopes without the factor (Surfcore's reading, not compared)."""
    size = rig_size(d)
    box = np.zeros((0, 3))
    if not d["constraints"]:
        lo, hi = rig_box(d)
        box = box_corners(np.array([lo, hi]))
    C, D = _dedupe(np.vstack(vals_c), np.vstack(vals_d), 1e-7 * size)      # (samples that coincide count once; the corners are not counted)
    Z = np.vstack(slopes + [box])
    scale = scale if slopes else 0.0

    def warp(C_, D_):
        go = solve_warp(np.vstack([C_, box]), np.vstack([D_, np.zeros((len(box), 3))]), np.zeros((0, 3)), eps=1e-7 * size, affine=False)
        if not len(Z):
            return go
        held = (np.linalg.norm(C_[:, None] - Z[None], axis=2).min(axis=1) <= 1e-7 * size)
        times = factor_field(Z, C_[~held])
        return lambda X: go(X) * (scale + (1.0 - scale) * times(X))[:, None]
    field, count = warp(C, D), len(C)
    if d["rigid"]:
        # The targets of one Add Rigid Targets move as one body, by the best fitting motion of their samples under the warp
        # (samples outside the region of interest stay); the flexible targets follow a second warp through these samples too.
        still = still_field(d, density, most)
        motions, Q, W, sets = {}, [], [], rigid_sets(d, density, most)
        for _g, (mode, names) in rigid_groups(d).items():
            names = [n for n in names if n in sets]
            if not names:                                   # (deleted since)
                continue
            P = np.vstack([sets[n] for n in names])
            to = P + field(P)
            if still is not None:
                keep = still(P)
                to[keep] = P[keep]
            go = rigid_fit(P, to, mode)
            motions.update({n: go for n in names})
            Q.append(P)
            W.append(go(P) - P)
        if Q:
            field = warp(*_dedupe(np.vstack([C] + Q), np.vstack([D] + W), 1e-7 * size))
            field.motions, field.rigid = motions, (np.vstack(Q), np.vstack(W))
    field.samples = (C, D)                                  # (for the stress)
    return field, count


def rigid_groups(d):
    """{group: (mode, target names)}: what one Add Rigid Targets added moves as one body (Alias' labels Rigid(0), Rigid(1) ...); targets
    of rigs saved before v0.465.0 have no group: each by itself."""
    out = {}
    for n, v in d["rigid"].items():
        out.setdefault(v[3] if len(v) > 3 else n, (v[2], []))[1].append(n)
    return out


def rigid_fit(P, Q, mode):
    """The motion (a function of points) of a body with the points P that follows Q best."""
    cp, cq = P.mean(axis=0), Q.mean(axis=0)
    if mode != "RIGID":
        t = cq - cp
        t = np.eye(3)["XYZ".index(mode)] * t if mode in ("X", "Y", "Z") else t
        return lambda X: np.asarray(X, float) + t
    U, _s, Vt = np.linalg.svd((P - cp).T @ (Q - cq))
    R = Vt.T @ np.diag([1.0, 1.0, np.sign(np.linalg.det(Vt.T @ U.T)) or 1.0]) @ U.T
    return lambda X: (np.asarray(X, float) - cp) @ R.T + cq


def sampling_points(d, density=None, most=None):
    """Draw Modifier Sampling (Alias: "visualize the sampling of the modifiers and constraints"): the samples rig_field uses, the
    modifiers' where they are now (Alias' rule: where they were), rigid targets', constraints', clampers' and the eight box corners."""
    density = rig_density(d) if density is None else density
    most = rig_max_samples(d) if most is None else most
    out = {"modifier": [], "constraint": [], "clamper": [], "box": [], "rigid": []}
    if as_alias(d):
        out["rigid"] = list(rigid_sets(d, density, most).values())
    for kind, T, _cont in d["constraints"].values():
        out["constraint"].append(_thin(piece_samples(d, kind, T, density)[0], most))
    for P in d["clampers"].values():
        out["clamper"].append(np.array(P, dtype=float).reshape(-1, 3))
    every = []
    pairs = [(name, name, kind, T) for name, (kind, T) in d["free"].items()]
    for a, b in d["predefined"]:
        oa = bpy.data.objects.get(a)
        if oa is not None:
            pairs.append((a, b) + tuple(_tuple(oa)))
    for a, b, kind, T in pairs:
        ob = bpy.data.objects.get(b)
        if ob is None:
            continue
        P0, fr = piece_samples(d, kind, T, density)
        k2, T2 = _tuple(ob)
        P1 = same_samples(d, kind, T2, fr) if k2 == kind else P0
        idx = np.linspace(0, len(P0) - 1, min(len(P0), most)).round().astype(int)
        out["modifier"].append((P0 if as_alias(d) else P1)[idx])
        every.append(P0)
    if every and as_alias(d) and not d["constraints"]:
        out["box"].append(box_corners(np.array(rig_box(d))))
    elif every and not as_alias(d):
        for n, v in list(d["flexible"].items()) + list(d["rigid"].items()):
            every.append(_world_of(n, v[0], v[1]))
        for P in out["constraint"] + out["clamper"]:
            every.append(P)
        out["box"].append(box_corners(np.vstack(every)))
    return {key: (np.vstack(v) if v else np.zeros((0, 3))) for key, v in out.items()}


def rigid_motion(P, Q, mode):
    """P moved as a whole to follow Q (its points moved by the warp)."""
    t = (Q - P).mean(axis=0)
    if mode in ("X", "Y", "Z"):
        i = "XYZ".index(mode)
        return P + np.eye(3)[i] * t[i]
    if mode == "TRANSLATE" or len(P) < 3:
        return P + t
    cp, cq = P.mean(axis=0), Q.mean(axis=0)
    U, _s, Vt = np.linalg.svd((P - cp).T @ (Q - cq))
    s = np.sign(np.linalg.det(Vt.T @ U.T)) or 1.0
    R = Vt.T @ np.diag([1.0, 1.0, s]) @ U.T
    return (P - cp) @ R.T + cq


_stats = {}                   # rig name: (Number of Samples, Status)
_waiting = set()              # Auto Update off: rigs changed since the last Go
_clamp_view = {}              # Draw Clamp Visualization: target name: (world points, clamped mask) as last written
_sample_view = {}             # Draw Modifier Sampling: rig name: {"modifier", "constraint", "clamper", "box", "rigid"} world points
_stress = {}                  # rig name: [(place, move, arrow length)] of the largest stress, when it is over Alias' threshold (rigstress.py)
_moves = {}                   # rig name: (samples, moves) of its modifiers, for Draw Modifier Sampling
_sample_lines = {}            # rig name: (the rigid targets' samples, their moves) of its last evaluation


# --------------------------------------------------------------------------- NURBS Control: Fitting Objective, Fitting Effort

# Alias' NURBS Control (help: Hull Shape (Explicit) "optimizes fitting for hull shape ... explicit control of minimum degree and
# spans. If the boundary field is checked, the fitting is optimized for patch boundaries"; Accurate (Adaptive) "optimizes fitting
# for accuracy ... determines the minimum number of spans necessary for an accurate representation of the modified shape";
# Fitting Effort Low / Medium / High / Custom: "the larger the number, the tighter the gap ... inserts more spans"). Defaults from
# Alias 2027's DefaultPrefs.json: MinDegreeExplicit 3, MinDegreeAdaptive 5, MinSpans 1, FitBoundary 1, FittingEffort 3.0,
# FittingEffortCategory 2 (read here as the third entry, High = 3, with Low = 1, Medium = 2: a guess), NurbsWarpMethod 1
# (Hull Shape: Alias 2027.1's window shows it for a new rig). The rule below is plain
# geometry, NOT compared with Alias: Accurate refits through the warped shape, measures the fit against the warp of the shape before
# the rig and halves the spans that are farther off than the effort's tolerance (1 mm at effort 1, ten times tighter per step).
OBJECTIVES = [("EXPLICIT", "Hull Shape (Explicit)", "Optimizes fitting for hull shape: the targets keep the Minimum Degree and "
               "Spans given (Alias' default degree 3)"),
              ("ADAPTIVE", "Accurate (Adaptive)", "Optimizes fitting for accuracy: as many spans as an accurate representation of "
               "the modified shape needs (Fitting Effort), Alias' default degree 5")]
EFFORTS = [("LOW", "Low", "Fitting Effort 1"), ("MEDIUM", "Medium", "Fitting Effort 2"), ("HIGH", "High", "Fitting Effort 3"),
           ("CUSTOM", "Custom", "The value of the slider")]
EFFORT_VALUES = {"LOW": 1.0, "MEDIUM": 2.0, "HIGH": 3.0}
MIN_DEGREE_EXPLICIT, MIN_DEGREE_ADAPTIVE = 3, 5
MAX_FIT_SPANS = 64            # Accurate stops splitting a direction at so many spans (Minimum Spans' largest value)


def fitting(d):
    """The rig's NURBS Control: (objective, boundary, (degree u, v), (spans u, v), effort value). Rigs saved before have no keys:
    Hull Shape with Boundary, as they were built."""
    obj = d.get("objective", "EXPLICIT")
    deg = d.get("min_degree_adaptive", [MIN_DEGREE_ADAPTIVE] * 2) if obj == "ADAPTIVE" else d["min_degree"]
    cat = d.get("effort", "HIGH")
    return obj, bool(d.get("boundary", True)), tuple(deg), tuple(d["min_spans"]), \
        float(d.get("effort_value", 3.0)) if cat == "CUSTOM" else EFFORT_VALUES[cat]


def effort_tolerance(effort, scene=None):
    """Accurate's tolerance (scene units) at a Fitting Effort: 1 mm at 1, 0.1 mm at 2, 0.01 mm (Alias' default positional
    tolerance) at 3; Surfcore's own scale."""
    from .units import mm_per_unit
    return 10.0 ** (1.0 - float(effort)) / mm_per_unit(scene or bpy.context.scene)


def _test_params(knots, deg, q=4, least=32):
    """Parameters to measure a fit at: q inside every span (between the fit's samples), at least `least` along the direction, and
    the two ends."""
    k = np.asarray(knots, dtype=float)
    br = np.unique(k[deg:len(k) - deg])
    q = max(q, -(-least // max(len(br) - 1, 1)))
    t = [br[0], br[-1]]
    for a, b in zip(br[:-1], br[1:]):
        t += [a + (b - a) * (2 * j + 1) / (2 * q) for j in range(q)]
    return np.array(sorted(t))


def _spans_over(knots, deg, t, err, tol):
    """Fractions of the domain at the middles of the spans in which err (at parameters t) exceeds tol."""
    k = np.asarray(knots, dtype=float)
    br = np.unique(k[deg:len(k) - deg])
    a, b = br[0], br[-1]
    if len(br) - 1 >= MAX_FIT_SPANS:
        return []
    i = np.clip(np.searchsorted(br, t, side="right") - 1, 0, len(br) - 2)
    bad = sorted(set(int(j) for j in i[err > tol]))
    return [((br[j] + br[j + 1]) / 2 - a) / (b - a) for j in bad]


def _plain_surface(sc, T, fn):
    """Hull Shape without Boundary: one least squares fit of every CV (edges included) to the moved points of a grid."""
    from .conformrig import _rational, _samples, _unclamped, basis_matrix, mapped_surface
    if _rational(T[7]) or _unclamped(T[2], T[0]) or _unclamped(T[3], T[1]):
        return mapped_surface(sc, T, fn)
    u, v = _samples(T[2], T[0]), _samples(T[3], T[1])
    X = np.array(sc.surface_eval(T, [(float(a), float(b)) for a in u for b in v])[0], dtype=float)
    Y = fn(X).reshape(len(u), len(v), 3)
    Pu, Pv = np.linalg.pinv(basis_matrix(T[2], T[0], u)), np.linalg.pinv(basis_matrix(T[3], T[1], v))
    return np.einsum("ia,abk,jb->ijk", Pu, Y, Pv).reshape(-1, 3)


def adaptive_fit(sc, kind, T, fn, tol, keep=None, rounds=12):
    """Accurate (Adaptive): the target (world tuple, already at the minimums) refitted through its warped shape; spans farther off
    than tol from the warp of the shape before the rig are halved and the fit made again. keep(T): a mask of CVs that stay where
    they are (Region of Interest), measured as written. Returns (tuple, CVs, largest error)."""
    from .conformrig import _rational, _to_domain, _unclamped, mapped_curve, mapped_surface
    surf = kind == "S"
    err = 0.0
    for _round in range(rounds):
        C = mapped_surface(sc, T, fn) if surf else mapped_curve(sc, T, fn)
        if (_rational(T[7]) or _unclamped(T[2], T[0]) or _unclamped(T[3], T[1])) if surf else \
                (_rational(T[3]) or _unclamped(T[1], T[0])):
            return T, C, None                                  # rational / periodic: the CVs are mapped, nothing to refine
        if keep is not None:
            m = keep(T)
            if m is not None and m.any():
                C = np.where(m[:, None], np.array(T[6] if surf else T[2], dtype=float), C)
        if surf:
            F = T[:6] + ([tuple(map(float, p)) for p in C], T[7])
            us, vs = _test_params(T[2], T[0], 8), _test_params(T[3], T[1], 8)
            uv = [(float(a), float(b)) for a in us for b in vs]
            want = fn(np.array(sc.surface_eval(T, uv)[0], dtype=float))
            E = np.linalg.norm(np.array(sc.surface_eval(F, uv)[0], dtype=float) - want, axis=1).reshape(len(us), len(vs))
            err = float(E.max())
            if err <= tol:
                break
            fu = _spans_over(T[2], T[0], us, E.max(axis=1), tol)
            fv = _spans_over(T[3], T[1], vs, E.max(axis=0), tol)
            if not fu and not fv:
                break
            dom = [(T[2][T[0]], T[2][len(T[2]) - T[0] - 1]), (T[3][T[1]], T[3][len(T[3]) - T[1] - 1])]
            for d_, fr in (("u", fu), ("v", fv)):
                for f in sorted(fr, reverse=True):              # (fractions of the domain as it was: inserting keeps the others)
                    T = sc.surface_insert_knot(T, d_, float(f))
            T = (T[0], T[1], _to_domain(T[2], T[0], *dom[0]), _to_domain(T[3], T[1], *dom[1]), T[4], T[5], T[6], T[7])
        else:
            F = (T[0], T[1], [tuple(map(float, p)) for p in C], T[3])
            ts = _test_params(T[1], T[0], 16)
            want = fn(np.array([sc.curve_eval(T, float(t), 0)[0] for t in ts], dtype=float))
            e = np.linalg.norm(np.array([sc.curve_eval(F, float(t), 0)[0] for t in ts], dtype=float) - want, axis=1)
            err = float(e.max())
            if err <= tol:
                break
            fr = _spans_over(T[1], T[0], ts, e, tol)
            if not fr:
                break
            a, b = T[1][T[0]], T[1][len(T[1]) - T[0] - 1]
            for f in sorted(fr, reverse=True):
                T = sc.curve_insert_knot(T, float(f))
            T = (T[0], _to_domain(T[1], T[0], a, b), T[2], T[3])
    return T, C, err


def _all_met(U, deg, u, n):
    """Do the ascending parameters u fix all n CVs (each has one of its own under its basis function)?"""
    j = 0
    for i in range(n):
        lo, hi = U[i], U[i + deg + 1]
        while j < len(u) and not (lo < u[j] < hi or (i == 0 and u[j] == U[deg]) or (i == n - 1 and u[j] == U[n])):
            j += 1
        if j == len(u):
            return False
        j += 1
    return True


def alias_curve(sc, T, fn, stay=None):
    """New CVs of curve T after the point map fn as Alias 2027.1's Hull Shape: the ends where the map takes them, the second CVs
    along the mapped end tangents' normal planes (J^-T t), their distances and the CVs between by least squares through
    (degree + 2) x (CVs - degree) + 1 points evenly over the parameter. stay: a rig's still_field: the points outside its region of interest stay where they were."""
    from .conformrig import _rational, _unclamped, basis_matrix, mapped_curve
    deg, U, P = T[0], np.asarray(T[1], float), np.array(T[2], dtype=float)
    n = len(P)
    if _rational(T[3]) or _unclamped(U, deg) or deg < 3 or n < 4:
        C = mapped_curve(sc, T, fn)
        return np.where(stay(_graph("C", T)[0])[:, None], P, C) if stay is not None else C
    u = np.linspace(U[deg], U[n], (deg + 2) * (n - deg) + 1)
    if not _all_met(U, deg, u, n):         # spans shorter than the step: their CVs would be left open
        br = np.unique(U[deg:n + 1])
        u = np.unique(np.r_[u, np.interp(np.linspace(0, len(br) - 1, (deg + 2) * (len(br) - 1) + 1), np.arange(len(br)), br)])
    B = basis_matrix(U, deg, u)
    X = B @ P
    F = fn(X)
    still = np.zeros(len(X), bool) if stay is None else stay(X)
    F[still] = X[still]
    h = 1e-5 * (float(np.linalg.norm(P.max(axis=0) - P.min(axis=0))) or 1.0)

    def way(p, t, held):
        if not held:
            E = np.eye(3) * h
            J = ((fn(p + E) - fn(p - E)) / (2 * h)).T
            try:
                v = np.linalg.solve(J.T, t)
                t = v if np.isfinite(v).all() else t
            except np.linalg.LinAlgError:
                pass
        return t / (np.linalg.norm(t) or 1.0)
    a, b = way(P[0], P[1] - P[0], still[0]), way(P[-1], P[-2] - P[-1], still[-1])
    k, q = n - 4, len(u)
    A, R = np.zeros((3 * q, 3 * k + 2)), F - np.outer(B[:, 0] + B[:, 1], F[0]) - np.outer(B[:, -1] + B[:, -2], F[-1])
    for c in range(3):
        A[c * q:(c + 1) * q, c * k:(c + 1) * k] = B[:, 2:-2]
        A[c * q:(c + 1) * q, 3 * k], A[c * q:(c + 1) * q, 3 * k + 1] = B[:, 1] * a[c], B[:, -2] * b[c]
    z = _solve_symmetric(A.T @ A, (A.T @ R.T.ravel())[:, None])[:, 0]
    C = np.zeros((n, 3))
    C[0], C[1], C[-2], C[-1] = F[0], F[0] + z[3 * k] * a, F[-1] + z[3 * k + 1] * b, F[-1]
    C[2:-2] = z[:3 * k].reshape(3, k).T
    return C


def alias_surface(sc, T, fn, stay=None):
    """New CVs of surface T after the point map fn as Alias 2027.1's Hull Shape with Boundary: the corners where the map takes them,
    each edge by least squares through 4 points per span and one, at least 7 (exact); the CVs inside by least squares with the
    edges held (Alias' own rule is not found: within 0.6 % of the move)."""
    from .conformrig import _rational, _unclamped, basis_matrix, mapped_surface
    if _rational(T[7]) or _unclamped(T[2], T[0]) or _unclamped(T[3], T[1]):
        C = mapped_surface(sc, T, fn)
        return np.where(stay(_graph("S", T)[0])[:, None], np.array(T[6], dtype=float).reshape(-1, 3), C) if stay is not None else C
    P = np.array(T[6], dtype=float).reshape(T[4], T[5], 3)
    if stay is not None:
        move = fn
        fn = lambda X: np.where(stay(X)[:, None], X, move(X))

    def params(knots, deg, least):
        br = np.unique(np.asarray(knots, float)[deg:len(knots) - deg])
        m = max(least, 4 * (len(br) - 1) + 1, len(knots) - deg + least - 7)      # (at least as many points as CVs: degree 6 and 7)
        return np.interp(np.linspace(0, len(br) - 1, m), np.arange(len(br)), br)

    def held(B, F, E0, E1):              # rows of F fitted, the first and last CVs given
        if B.shape[1] < 3:
            return np.stack([E0, E1])
        M = B[:, 1:-1]
        R = F - np.multiply.outer(B[:, 0], E0) - np.multiply.outer(B[:, -1], E1)
        X = _solve_symmetric(M.T @ M, M.T @ R.reshape(len(R), -1)).reshape((M.shape[1],) + R.shape[1:])
        return np.concatenate([E0[None], X, E1[None]])
    Ku, Kv, du, dv = T[2], T[3], T[0], T[1]
    Bu, Bv = basis_matrix(Ku, du, params(Ku, du, 7)), basis_matrix(Kv, dv, params(Kv, dv, 7))
    C = np.zeros_like(P)
    at = lambda Q: fn(Q.reshape(-1, 3)).reshape(Q.shape)
    for j in (0, -1):
        F = at(Bu @ P[:, j])
        C[:, j] = held(Bu, F, F[0], F[-1])
        F = at(Bv @ P[j])
        C[j] = held(Bv, F, F[0], F[-1])
    if T[4] > 2 and T[5] > 2:
        Bu, Bv = basis_matrix(Ku, du, params(Ku, du, 11)), basis_matrix(Kv, dv, params(Kv, dv, 11))
        border = C.copy()
        border[1:-1, 1:-1] = 0
        G = at(np.einsum("ai,bj,ijk->abk", Bu, Bv, P)) - np.einsum("ai,bj,ijk->abk", Bu, Bv, border)
        Mu, Mv = Bu[:, 1:-1], Bv[:, 1:-1]
        X = _solve_symmetric(Mu.T @ Mu, np.einsum("ai,abk->ibk", Mu, G).reshape(Mu.shape[1], -1)).reshape(Mu.shape[1], -1, 3)
        Y = np.swapaxes(X, 0, 1)
        X = _solve_symmetric(Mv.T @ Mv, np.einsum("bj,bik->jik", Mv, Y).reshape(Mv.shape[1], -1)).reshape(Mv.shape[1], -1, 3)
        C[1:-1, 1:-1] = np.swapaxes(X, 0, 1)
    return C.reshape(-1, 3)


def _fit_targets(d, flex, fn, roi):
    """The flexible NURBS targets refitted after the rig's NURBS Control; roi: CVs outside the region of interest keep their place."""
    from .conformrig import mapped_curve, mapped_surface
    from .rigs import refined
    sc = sys.modules[__package__].sc
    objective, boundary, deg, spans, effort = fitting(d)
    tol = effort_tolerance(effort)
    for o, (kind, T) in zip([o for o, _b in flex], refined([b for _o, b in flex], (deg, spans))):
        if objective == "ADAPTIVE":
            T, C, _err = adaptive_fit(sc, kind, T, fn, tol, (lambda T_, k_=kind: outside(d, k_, T_)) if roi else None)
        elif kind == "S":
            C = mapped_surface(sc, T, fn) if boundary else _plain_surface(sc, T, fn)
        else:
            C = mapped_curve(sc, T, fn)
        _put(o, kind, T, C, outside(d, kind, T) if roi else None)


def _fit_alias(d, flex, fn, stay, fit):
    """Hull Shape with Boundary of a rig with Alias' rule: surfaces alias_surface, curves alias_curve; stay: still_field(d)."""
    from .rigs import refined
    sc = sys.modules[__package__].sc
    for o, (kind, T) in zip([o for o, _b in flex], refined([b for _o, b in flex], fit)):
        C = alias_surface(sc, T, fn, stay) if kind == "S" else alias_curve(sc, T, fn, stay)
        _put(o, kind, T, C)
        if stay is not None:
            _clamp_view[o.name] = (np.array(C, dtype=float), stay(_graph(kind, T)[0]))


def apply(rig):
    """The targets from their shapes before the rig, deformed by the modifiers as they are now. The number of samples."""
    from .latticerig import _write_tuple
    from .rigs import move_from
    d = data(rig)
    _waiting.discard(rig.name)
    if setting("trim_shrink", False):
        _trim_shrink(rig, d)
    try:
        field, ns = rig_field(d)
    except Exception as e:
        _stats[rig.name] = (0, f"Failed: {e}")
        raise
    _stats[rig.name] = (ns, "Done" if field is not None else "No modifiers")
    _sample_view[rig.name] = sampling_points(d)
    if _find_stress(rig, d, field):                    # (as Alias: the targets stay as they were last)
        _stats[rig.name] = (ns, FAILED)
        return ns
    for n in d["flexible"]:
        _clamp_view.pop(n, None)
    flex = [(bpy.data.objects.get(n), (k, T if k == "M" else _as(k, T))) for n, (k, T) in d["flexible"].items()]
    flex = [(o, b) for o, b in flex if o is not None]
    meshes = [(o, T) for o, (k, T) in flex if k == "M"]
    flex = [(o, b) for o, b in flex if b[0] != "M"]
    roi = bool(d.get("roi", False))         # (new rigs: on, as Alias; rigs saved before v0.448.0 have no key: off, as they were built)
    if field is None:
        for o, (kind, T) in flex:
            _write_tuple(o, kind, T)
        for o, T in meshes:
            _put(o, "M", T)
    else:
        fn = lambda X: X + field(X)
        fit = (tuple(d["min_degree"]), tuple(d["min_spans"]))
        if fitting(d)[:2] != ("EXPLICIT", True):  # NURBS Control other than Hull Shape with Boundary (rigs saved before: that one)
            _fit_targets(d, flex, fn, roi)
        elif as_alias(d):
            _fit_alias(d, flex, fn, still_field(d) if roi else None, fit)
        elif not roi:
            move_from([o for o, _b in flex], fn, [b for _o, b in flex], fit)
        else:                                     # Region of Interest: CVs outside the region keep their place
            from .conformrig import mapped_curve, mapped_surface
            from .rigs import refined
            sc = sys.modules[__package__].sc
            for o, (kind, T) in zip([o for o, _b in flex], refined([b for _o, b in flex], fit)):
                C = mapped_surface(sc, T, fn) if kind == "S" else mapped_curve(sc, T, fn)
                _put(o, kind, T, C, outside(d, kind, T))
        for o, T in meshes:
            V = _world_of(o.name, "M", T)
            _put(o, "M", T, fn(V), outside(d, "M", T, o) if roi else None)
    motions = getattr(field, "motions", {})
    if hasattr(field, "rigid"):
        _sample_lines[rig.name] = field.rigid
    else:
        _sample_lines.pop(rig.name, None)
    for n, (kind, T, mode) in ((n, v[:3]) for n, v in d["rigid"].items()):
        o = bpy.data.objects.get(n)
        if o is None:
            continue
        P = _world_of(n, kind, T)
        _put(o, kind, T, None if field is None else motions[n](P) if n in motions else rigid_motion(P, P + field(P), mode))
    return ns


FAILED = "Failed. Stress exceeds threshold."          # (Alias' words)


def _find_stress(rig, d, field):
    """True when the rig's stress is over Alias' threshold (rigstress.py): its place is noted for the red arrow. Rigs made before
    Alias' rule (as_alias) have none."""
    from .rigstress import THRESHOLD, pull, stress
    _stress.pop(rig.name, None)
    _moves.pop(rig.name, None)
    P, V = getattr(field, "samples", (None, None))
    if P is None:
        return False
    on = np.abs(V).max(axis=1) > 0
    _moves[rig.name] = (P[on], V[on])
    most, i = stress(P, V)
    if most <= THRESHOLD:
        return False
    _stress[rig.name] = [(P[i], pull(P, V, i), 0.08 * rig_size(d))]
    return True


def _trim_shrink(rig, d):
    """Apply Trim-Shrink to Output (Alias: "the associated output surfaces are trim-shrunk before any shape change"): a trimmed
    flexible surface is cut down to its trim's uv box once, before the rig changes it (the rig keeps the whole one for Revert)."""
    from .importing import TRIM_KEY
    from .surfedit import shrunk
    from .trimedge import loops_of
    done = d.setdefault("shrunk", {})
    for n, (kind, T) in list(d["flexible"].items()):
        o = bpy.data.objects.get(n)
        loops = loops_of(o) if o is not None and kind == "S" and n not in done else []
        if not loops:
            continue
        part, new = shrunk(_as(kind, T), loops)
        done[n] = [T, o[TRIM_KEY]]
        rec = json.loads(o[TRIM_KEY])
        rec["loops"] = new
        o[TRIM_KEY] = json.dumps(rec)
        d["flexible"][n] = ["S", [list(x) if isinstance(x, tuple) else x for x in part]]
        _save(rig, d)


def _unshrink(d, n, o):
    """The whole surface and trim of a target shrunk by the rig back; True when it was shrunk."""
    from .importing import TRIM_KEY
    from .latticerig import _write_tuple
    orig = d.get("shrunk", {}).pop(n, None)
    if orig is None or o is None:
        return False
    o[TRIM_KEY] = orig[1]
    _write_tuple(o, "S", _as("S", orig[0]))
    return True


# --------------------------------------------------------------------------- following the modifiers

_index = {"key": None, "map": {}}


def _drivers():
    """{modifier name: [rig names]}, built again when the rig data or the file changes."""
    key = (bpy.data.filepath, len(bpy.data.objects))
    if _index["key"] != key:
        m = {}
        for r in rigs():
            try:
                d = data(r)
            except (TypeError, ValueError):
                continue
            for n in list(d["free"]) + [b for _a, b in d["predefined"]] + [a for a, _b in d["predefined"]]:
                m.setdefault(n, []).append(r.name)
        _index["key"], _index["map"] = key, m
    return _index["map"]


def on_changed(names):
    """Called from the depsgraph handler with the names of changed curves and surfaces: rigs whose modifiers moved follow."""
    m = _drivers()
    todo = {r for n in names for r in m.get(n, ())}
    for r in todo:
        rig = bpy.data.objects.get(r)
        if is_rig(rig) and not auto_update(rig=rig):
            _waiting.add(r)
            _stats[r] = (_stats.get(r, (0, ""))[0], "Waiting for Go")
        elif is_rig(rig):
            try:
                apply(rig)
            except Exception as e:
                print(f"surfcore: transformer rig update failed: {e!r}")


# --------------------------------------------------------------------------- operators

def _picked(context):
    from .prompts import _picked_inputs
    return [o for o in _picked_inputs(context) if not is_rig(o)]


def _cv_targets(obs):
    from .rigs import _targets
    return _targets(obs)


def _pieces(obs):
    """What can be a modifier or a constraint: curves, surfaces and construction points."""
    return [o for o in obs if is_point(o) or _cv_targets([o])]


def _any_targets(obs):
    """Surfaces, curves and plain meshes (targets may be meshes, as Alias' help says)."""
    return [o for o in obs if _cv_targets([o]) or is_mesh_target(o)]


class _Tool:
    bl_options = {'REGISTER', 'UNDO'}
    go = False                                    # Go: evaluates also while Auto Update is off

    def _rig(self, context):
        r = current(context)
        if r is None:
            self.report({'INFO'}, f"{self.bl_label}: make a rig first (Transformer Rig)")
        return r

    def _done(self, context, rig, d, what):
        _save(rig, d)
        _worked[0] = rig.session_uid
        if setting("show_original", False, context.scene) and not setting("show_all", False, context.scene):
            hide_changed(context.scene)               # new targets hidden too
        if not auto_update(context.scene, rig) and not self.go:
            _waiting.add(rig.name)
            _stats[rig.name] = (_stats.get(rig.name, (0, ""))[0], "Waiting for Go")
            self.report({'INFO'}, f"{self.bl_label}: {what}; Auto Update is off: Go updates the targets")
            return {'FINISHED'}
        try:
            ns = apply(rig)
        except Exception as e:                    # e.g. a singular set of samples
            self.report({'WARNING'}, f"{self.bl_label}: the rig could not be evaluated ({e})")
            return {'FINISHED'}
        if rig.name in _stress:
            self.report({'WARNING'}, f"{self.bl_label}: {what}; {FAILED} The targets stay as they were; move the modifiers less, or farther from the constraints")
            return {'FINISHED'}
        self.report({'INFO'}, f"{self.bl_label}: {what}; {ns} samples")
        return {'FINISHED'}


class SURFCORE_OT_transformer_rig(_Tool, bpy.types.Operator):
    """Transformer Rig (Alias: Object Edit): a rig on the picked surfaces, curves and meshes (flexible targets); add modifiers
    and constraints, then move the modifiers: the targets follow"""
    bl_idname = "surfcore.transformer_rig"
    bl_label = "Transformer Rig"
    min_degree_u: IntProperty(name="Minimum Degree U", default=3, min=1, max=9,
                              description="Alias' NURBS Control: targets of lower degree are raised to it (exact) so they can "
                                          "follow the rig")
    min_degree_v: IntProperty(name="Minimum Degree V", default=3, min=1, max=9)
    min_spans_u: IntProperty(name="Minimum Spans U", default=1, min=1, max=64,
                             description="Alias' NURBS Control: every span of the targets is split evenly into the fewest "
                                         "equal parts giving at least this many")
    min_spans_v: IntProperty(name="Minimum Spans V", default=1, min=1, max=64)
    fitting_objective: EnumProperty(name="Fitting Objective", items=OBJECTIVES, default="EXPLICIT",
                                    description="Alias' NURBS Control: how the changed targets are fitted back to NURBS (Hull Shape "
                                                "is the default, as in Alias 2027.1)")
    boundary: BoolProperty(name="Boundary", default=True,
                           description="Hull Shape: the fitting is optimized for patch boundaries (the edges fitted by "
                                       "themselves; Alias' default on); off: one least squares fit of every CV")
    adaptive_degree_u: IntProperty(name="Minimum Degree U", default=MIN_DEGREE_ADAPTIVE, min=1, max=9,
                                   description="Accurate's minimum degree (Alias' default 5)")
    adaptive_degree_v: IntProperty(name="Minimum Degree V", default=MIN_DEGREE_ADAPTIVE, min=1, max=9)
    fitting_effort: EnumProperty(name="Fitting Effort", items=EFFORTS, default="HIGH",
                                 description="Accurate: the larger the effort, the tighter the gap (more spans) and the longer a "
                                             "modification takes (here 1 mm at Low, 0.1 mm at Medium, 0.01 mm at High)")
    effort_value: FloatProperty(name="Effort", default=3.0, min=1.0, max=5.0,
                                description="Custom Fitting Effort (1 = 1 mm, ten times tighter per step)")

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "fitting_objective")
        adaptive = self.fitting_objective == "ADAPTIVE"
        for p in (("adaptive_degree_u", "adaptive_degree_v") if adaptive else ("min_degree_u", "min_degree_v")) \
                + ("min_spans_u", "min_spans_v"):
            lay.prop(self, p)
        if adaptive:
            lay.prop(self, "fitting_effort")
            if self.fitting_effort == "CUSTOM":
                lay.prop(self, "effort_value")
        else:
            lay.prop(self, "boundary")
        draw_options(lay, context, nurbs=False)

    def execute(self, context):
        obs = _any_targets(_picked(context))
        if not obs:
            self.report({'INFO'}, "Transformer Rig: pick the surfaces, curves or meshes to change (flexible targets)")
            return {'CANCELLED'}
        rig = bpy.data.objects.new("Transformer Rig", None)
        (context.collection or context.scene.collection).objects.link(rig)
        d = {"flexible": {o.name: _target_tuple(o) for o in obs}}
        P = np.vstack([_world_of(n, v[0], v[1]) for n, v in d["flexible"].items()])
        lo, hi = P.min(axis=0), P.max(axis=0)
        rig.location = (lo + hi) / 2
        rig.empty_display_type = 'CUBE'
        rig.empty_display_size = float(max((hi - lo).max() / 2, 1e-3))
        rig.hide_render = True
        d = {"flexible": d["flexible"], "rigid": {}, "free": {}, "predefined": [], "constraints": {},
             "clampers": {}, "min_degree": [self.min_degree_u, self.min_degree_v],
             "min_spans": [self.min_spans_u, self.min_spans_v], "roi": True,
             "auto_update": NEW_AUTO_UPDATE, "max_samples": NEW_MAX_SAMPLES, "density": NEW_DENSITY, "rule": RULE,
             "objective": self.fitting_objective, "boundary": self.boundary,
             "min_degree_adaptive": [self.adaptive_degree_u, self.adaptive_degree_v],
             "effort": self.fitting_effort, "effort_value": self.effort_value}
        _save(rig, d)
        _worked[0] = rig.session_uid
        self.report({'INFO'}, f"Transformer Rig: {len(obs)} flexible target(s); add modifiers (Add Free Modifiers)")
        return {'FINISHED'}


class SURFCORE_OT_transformer_rig_flexible(_Tool, bpy.types.Operator):
    """Add Flexible Targets (Alias): surfaces, curves or meshes whose shape the rig changes"""
    bl_idname = "surfcore.transformer_rig_flexible"
    bl_label = "Add Flexible Targets"

    def execute(self, context):
        rig = self._rig(context)
        if rig is None:
            return {'CANCELLED'}
        d = data(rig)
        obs = [o for o in _any_targets(_picked(context)) if o.name not in parts(d) or o.name in d["rigid"]]
        if not obs:
            self.report({'INFO'}, "Add Flexible Targets: pick surfaces, curves or meshes not yet in the rig")
            return {'CANCELLED'}
        for o in obs:
            if o.name in d["rigid"]:                       # Alias' menu switches a target between rigid and flexible
                kind, T = d["rigid"].pop(o.name)[:2]
                d["flexible"][o.name] = [kind, T]
            else:
                d["flexible"][o.name] = _target_tuple(o)
        return self._done(context, rig, d, f"{len(obs)} flexible target(s) added")


class SURFCORE_OT_transformer_rig_rigid(_Tool, bpy.types.Operator):
    """Add Rigid Targets (Alias): surfaces, curves or meshes that move with the modification but keep their shape"""
    bl_idname = "surfcore.transformer_rig_rigid"
    bl_label = "Add Rigid Targets"
    mode: EnumProperty(name="Rigid", items=RIGID_MODES, default="RIGID",
                       description="Alias' rigid target menu: Rigid, Rigid Translate, or translation along one world axis")

    def execute(self, context):
        rig = self._rig(context)
        if rig is None:
            return {'CANCELLED'}
        d = data(rig)
        obs = [o for o in _any_targets(_picked(context)) if o.name not in parts(d) or o.name in d["flexible"] or o.name in d["rigid"]]
        if not obs:
            self.report({'INFO'}, "Add Rigid Targets: pick surfaces, curves or meshes")
            return {'CANCELLED'}
        if all(o.name in d["rigid"] for o in obs):          # only another mode: it holds for the whole group
            for _g, (_mode, names) in rigid_groups(d).items():
                if any(o.name in names for o in obs):
                    for n in names:
                        d["rigid"][n][2] = self.mode
            return self._done(context, rig, d, f"{len(obs)} rigid target(s)")
        for o in obs:
            if o.name in d["rigid"]:
                d["flexible"][o.name] = d["rigid"].pop(o.name)[:2]
        used = {v[3] for v in d["rigid"].values() if len(v) > 3}
        group = min(i for i in range(len(used) + 1) if i not in used)      # Alias' Rigid(n): the lowest free number
        for o in obs:
            kind, T = d["flexible"].pop(o.name) if o.name in d["flexible"] else _target_tuple(o)
            d["rigid"][o.name] = [kind, T, self.mode, group]
        return self._done(context, rig, d, f"{len(obs)} rigid target(s)")


class SURFCORE_OT_transformer_rig_free_modifier(_Tool, bpy.types.Operator):
    """Add Free Modifiers (Alias): curves, surfaces or points that shape the targets; move or edit them afterwards"""
    bl_idname = "surfcore.transformer_rig_free_modifier"
    bl_label = "Add Free Modifiers"

    def execute(self, context):
        rig = self._rig(context)
        if rig is None:
            return {'CANCELLED'}
        d = data(rig)
        obs = [o for o in _pieces(_picked(context)) if o.name not in parts(d)]
        if not obs:
            self.report({'INFO'}, "Add Free Modifiers: pick curves, surfaces or points that are not in the rig")
            return {'CANCELLED'}
        for o in obs:
            d["free"][o.name] = _tuple(o)
        return self._done(context, rig, d, f"{len(obs)} free modifier(s)")


class SURFCORE_OT_transformer_rig_predefined_modifier(_Tool, bpy.types.Operator):
    """Add Predefined Modifiers (Alias): pairs of similarly parameterized curves or surfaces, first the targets' current
    state, then the shape they should take"""
    bl_idname = "surfcore.transformer_rig_predefined_modifier"
    bl_label = "Add Predefined Modifiers"

    def execute(self, context):
        rig = self._rig(context)
        if rig is None:
            return {'CANCELLED'}
        d = data(rig)
        obs = [o for o in _pieces(_picked(context)) if o.name not in parts(d)]
        if len(obs) < 2:
            self.report({'INFO'}, "Add Predefined Modifiers: pick the origin and then the destination of each pair")
            return {'CANCELLED'}
        pairs = [(a.name, b.name) for a, b in zip(obs[0::2], obs[1::2]) if _tuple(a)[0] == _tuple(b)[0]]
        if not pairs:
            self.report({'INFO'}, "Add Predefined Modifiers: a pair is two curves, two surfaces or two points")
            return {'CANCELLED'}
        d["predefined"] += [list(p) for p in pairs]
        alone = len(obs) - 2 * len(pairs)
        return self._done(context, rig, d, f"{len(pairs)} predefined modifier pair(s)" + (f", {alone} pick(s) without a partner left out" if alone else ""))


def _edges_picked(context):
    """{"surface|edge": (surface, edge)} of the picked edges (Pick > Edge) and isoparms (Show Pick Mask)."""
    from .edges import edge_key, picked
    return {edge_key(e): e for e in picked(context.scene) if bpy.data.objects.get(e[0]) is not None}


def _forget(context):
    from .rigmask import forget
    forget(context)


def _edge_shape(d, name, edge):
    """The curve (world) along an edge or isoparm of a surface; of a target of the rig along its shape before the rig, which the rig starts from."""
    from . import trimedge
    from .edges import edge_curve
    from .surftools import surface_world
    base = d["flexible"].get(name) or d["rigid"].get(name)
    S = _as("S", base[1]) if base else surface_world(name)
    if trimedge.is_iso(edge):
        from .xsections import isoparm_path
        return isoparm_path(bpy.data.objects[name], edge, S)
    if trimedge.is_trim(edge):
        ob = bpy.data.objects[name]
        edge, uv = trimedge.find(ob, edge, S)
        if trimedge.is_trim(edge):
            return trimedge._along(S, uv, trimedge.loops_of(ob), trimedge._tolerances()[0])[0]
    return edge_curve(S, edge)


class SURFCORE_OT_transformer_rig_constraint(_Tool, bpy.types.Operator):
    """Add Constraints (Alias): curves, surfaces, points, edges (Pick > Edge) or isoparms (Show Pick Mask), also the targets' own, where the
    targets must not change; they delimit the modification"""
    bl_idname = "surfcore.transformer_rig_constraint"
    bl_label = "Add Constraints"
    continuity: EnumProperty(name="Continuity", items=CONTINUITY, default="POSITION",
                             description="Alias: continuity along a constraint, positional (Alias 2027.1's Default Constraint Type) or tangential")

    def execute(self, context):
        rig = self._rig(context)
        if rig is None:
            return {'CANCELLED'}
        d = data(rig)
        obs = [o for o in _pieces(_picked(context)) if o.name not in parts(d) or o.name in d["constraints"]]
        edges = _edges_picked(context)
        if not obs and not edges:
            self.report({'INFO'}, "Add Constraints: pick curves, surfaces, points, edges or isoparms")
            return {'CANCELLED'}
        try:
            shapes = {key: _edge_shape(d, *e) for key, e in edges.items()}
        except ValueError as e:                       # (a trim edge that is no longer there)
            self.report({'WARNING'}, f"Add Constraints: {e}")
            return {'CANCELLED'}
        for key, T in shapes.items():
            d["constraints"][key] = ["C", T, self.continuity]
        for o in obs:
            kind, T = d["constraints"][o.name][:2] if o.name in d["constraints"] else _tuple(o)
            d["constraints"][o.name] = [kind, T, self.continuity]
        _forget(context)
        return self._done(context, rig, d, f"{len(obs) + len(edges)} constraint(s)")


def clamp_at(context, region, rv3d, mouse):
    """The point of the curve or surface under the mouse (a curve near it wins, as in picking), or None."""
    from types import SimpleNamespace
    from mathutils import Vector
    from .borders import scene_ray_cast
    from .curves import _snap_radius
    from .measure import _curve_param_under
    from .viewmath import location_3d_to_region_2d, region_2d_to_origin_3d, region_2d_to_vector_3d
    best, near = None, _snap_radius()
    view = SimpleNamespace(region=region, region_data=rv3d)        # (from a palette button the context's region is the sidebar)
    for o in context.visible_objects:
        if "sc_curve" not in o or o.get("sc_display"):
            continue
        u = _curve_param_under(view, o, mouse)
        if u is None:
            continue
        p = sys.modules[__package__].sc.curve_eval(_as("C", _tuple(o)[1]), u, 0)[0]
        q = location_3d_to_region_2d(region, rv3d, Vector(tuple(p)))
        if q is not None and (q - Vector(mouse)).length < near:
            best, near = p, (q - Vector(mouse)).length
    if best is None:
        hit = scene_ray_cast(context, context.evaluated_depsgraph_get(), region_2d_to_origin_3d(region, rv3d, mouse),
                             region_2d_to_vector_3d(region, rv3d, mouse))
        best = hit[1] if hit[0] else None
    return None if best is None else [float(x) for x in best]


class SURFCORE_OT_transformer_rig_clamper(_Tool, bpy.types.Operator):
    """Add Clampers (Alias): click on geometry to place clamp points outside the region that should change: what lies nearer to
    them than to the modifiers stays where it is. Shift+click takes a clamp point away, Ctrl+Z the last click back; Enter, Esc or a right
    click: done"""
    bl_idname = "surfcore.transformer_rig_clamper"
    bl_label = "Add Clampers"

    def _ready(self, d):
        # (Alias 2027.1: the button is grey until the rig has targets, constraints and a modifier)
        if d["constraints"] and (d["flexible"] or d["rigid"]) and (d["free"] or d["predefined"]):
            return True
        self.report({'INFO'}, "Add Clampers: the rig needs targets, modifiers and constraints first")
        return False

    def _status(self, context):
        context.workspace.status_text_set("Add Clampers: click on any geometry to place a clamp point (Shift+click: take one away; "
                                          "Ctrl+Z: last click back; Enter / Esc / right click: done)")

    def _end(self, context):
        context.workspace.status_text_set(None)
        _redraw(context)

    def cancel(self, context):
        self._end(context)

    def invoke(self, context, event):
        from .prompts import running
        rig = self._rig(context)
        if rig is None or not self._ready(data(rig)):
            return {'CANCELLED'}
        if not as_alias(data(rig)):                            # a rig saved before: the picked objects hold their place
            return self.execute(context)
        self.rig, self.before = rig.name, []                   # the clamp points before each click
        self._status(context)
        running(self, self._stop)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _finish(self, context, clear=True):
        if clear:
            self._end(context)
        rig = bpy.data.objects.get(self.rig)
        if not self.before or not is_rig(rig):
            return {'CANCELLED'}
        self.before = []
        return self._done(context, rig, data(rig), f"{len(data(rig)['clampers'])} clamp point(s)")

    def _stop(self, context):
        """Another tool was chosen: the clamp points stay, as a step to undo of their own, before that tool's."""
        if self._finish(context) == {'FINISHED'}:
            try:
                bpy.ops.ed.undo_push(message=self.bl_label)
            except RuntimeError:
                pass

    def modal(self, context, event):
        from .prompts import stopped, view_under_mouse
        if stopped(self):                                      # (_stop has finished it)
            return {'CANCELLED'}
        if event.type == 'Z' and event.value == 'PRESS' and (event.ctrl or event.oskey) and not event.shift and self.before:
            rig = bpy.data.objects.get(self.rig)
            if is_rig(rig):
                d = data(rig)
                d["clampers"] = self.before.pop()
                _save(rig, d)
                _redraw(context)
            return {'RUNNING_MODAL'}
        if event.type in {'ESC', 'RET', 'NUMPAD_ENTER', 'RIGHTMOUSE'} and event.value == 'PRESS':
            return self._finish(context)
        if event.type == 'LEFTMOUSE' and event.value == 'PRESS' and not (event.ctrl or event.alt):
            at = view_under_mouse(context, event)
            rig = bpy.data.objects.get(self.rig)
            if at is None or not is_rig(rig):
                return {'PASS_THROUGH'}
            (region, rv3d), mouse = at
            d = data(rig)
            before = dict(d["clampers"])
            if event.shift:
                n = clamper_under(d, region, rv3d, mouse)
                if n is None:
                    return {'RUNNING_MODAL'}
                del d["clampers"][n]
            else:
                p = clamp_at(context, region, rv3d, mouse)
                if p is None:
                    return {'RUNNING_MODAL'}
                add_clamps(d, [p])
            _save(rig, d)
            self.before.append(before)
            _redraw(context)
            return {'RUNNING_MODAL'}
        return {'PASS_THROUGH'}

    def execute(self, context):
        """From a script: the picked points, or points along the picked curves and surfaces."""
        rig = self._rig(context)
        if rig is None:
            return {'CANCELLED'}
        d = data(rig)
        obs = [o for o in _picked(context) if as_alias(d) or o.name not in parts(d)]
        if not self._ready(d):
            return {'CANCELLED'}
        if not obs:
            self.report({'INFO'}, "Add Clampers: pick points, curves or surfaces outside the region to change")
            return {'CANCELLED'}
        for o in obs:
            if as_alias(d):
                add_clamps(d, _thin(_points_of(o), 9).tolist())
            else:
                d["clampers"][o.name] = _thin(_points_of(o)).tolist()
        return self._done(context, rig, d, f"{len(obs)} clamper(s)")


def add_clamps(d, points):
    """Clamp points added to a rig's data, each under a name of its own."""
    for p in points:
        i = 1
        while f"Clamp {i}" in d["clampers"]:
            i += 1
        d["clampers"][f"Clamp {i}"] = [[float(x) for x in p]]


def clamper_under(d, region, rv3d, mouse):
    """The name of the clamp point under the mouse, or None."""
    from mathutils import Vector
    from .curves import _snap_radius
    from .viewmath import location_3d_to_region_2d
    best, near = None, _snap_radius()
    for n, P in d["clampers"].items():
        q = location_3d_to_region_2d(region, rv3d, Vector(tuple(P[0])))
        if q is not None and (q - Vector(mouse)).length < near:
            best, near = n, (q - Vector(mouse)).length
    return best


class SURFCORE_OT_transformer_rig_remove(_Tool, bpy.types.Operator):
    """Remove From Rig (Alias): the picked targets, modifiers, constraints or clampers leave the rig (a target gets back
    its shape from before the rig)"""
    bl_idname = "surfcore.transformer_rig_remove"
    bl_label = "Remove From Rig"

    def execute(self, context):
        rig = self._rig(context)
        if rig is None:
            return {'CANCELLED'}
        d = data(rig)
        names = {o.name for o in _picked(context)} & parts(d) | _edges_picked(context).keys() & d["constraints"].keys()
        if not names:
            self.report({'INFO'}, "Remove From Rig: pick parts of the rig")
            return {'CANCELLED'}
        _forget(context)
        for n in names:
            base = d["flexible"].pop(n, None) or (d["rigid"].pop(n, None) or [None, None])[:2]
            o = bpy.data.objects.get(n)
            if base[0] is not None and o is not None:
                if not _unshrink(d, n, o):
                    _put(o, base[0], base[1])
                _show_again(context, [n])
            for key in ("free", "constraints", "clampers"):
                d[key].pop(n, None)
        d["predefined"] = [p for p in d["predefined"] if not set(p) & names]
        return self._done(context, rig, d, f"{len(names)} removed")


class SURFCORE_OT_transformer_rig_go(_Tool, bpy.types.Operator):
    """Go (Alias' Transformer Rig options): evaluate the rig again"""
    bl_idname = "surfcore.transformer_rig_go"
    bl_label = "Go"
    go = True

    def execute(self, context):
        rig = self._rig(context)
        if rig is None:
            return {'CANCELLED'}
        return self._done(context, rig, data(rig), "evaluated")


def targets(d):
    return list(d["flexible"]) + list(d["rigid"])


def _show_again(context, names):
    """Targets hidden by Show Original Geometry shown again (the rig ends, or they left it)."""
    from . import display_child
    for n in names:
        t = bpy.data.objects.get(n)
        for o in (t, display_child(t) if t is not None else None):
            if o is not None and o.name in context.view_layer.objects and o.hide_get():
                o.hide_set(False)


def _end(context, rig):
    _waiting.discard(rig.name)
    _stats.pop(rig.name, None)
    _lines.pop(rig.name, None)
    for kept in (_sample_view, _sample_lines, _stress, _moves):
        kept.pop(rig.name, None)
    _show_again(context, targets(data(rig)))
    bpy.data.objects.remove(rig)
    _index["key"] = _index["mkey"] = None
    _redraw(context)


class SURFCORE_OT_transformer_rig_revert(_Tool, bpy.types.Operator):
    """Revert (Alias' Transformer Rig): the targets get back their shapes from before the rig, the rig is deleted (moved
    modifiers stay where they are)"""
    bl_idname = "surfcore.transformer_rig_revert"
    bl_label = "Revert Transformer Rig"
    description = classmethod(tip)

    def execute(self, context):
        rig = self._rig(context)
        if rig is None:
            return {'CANCELLED'}
        d = data(rig)
        _end(context, rig)
        for n, v in list(d["flexible"].items()) + list(d["rigid"].items()):
            o = bpy.data.objects.get(n)
            if o is not None and not _unshrink(d, n, o):
                _put(o, v[0], v[1])
        self.report({'INFO'}, "Revert Transformer Rig: the original geometry is back")
        return {'FINISHED'}


class SURFCORE_OT_transformer_rig_commit(_Tool, bpy.types.Operator):
    """Commit (Alias' Transformer Rig): the changed targets are kept, the rig and its history are deleted"""
    bl_idname = "surfcore.transformer_rig_commit"
    bl_label = "Commit Transformer Rig"
    description = classmethod(tip)

    def execute(self, context):
        from .latticerig import mesh_output
        rig = self._rig(context)
        if rig is None:
            return {'CANCELLED'}
        if rig.name in _waiting:                    # Auto Update off: the last changes still wait for Go
            apply(rig)
        names = targets(data(rig))
        _show_again(context, names)
        meshes = mesh_output(context, rig, names) if setting("mesh_output", False, context.scene) else []
        _end(context, rig)
        self.report({'INFO'}, "Commit Transformer Rig: the changed geometry is kept" + (f", {len(meshes)} surface(s) as meshes" if meshes else ""))
        return {'FINISHED'}


# --------------------------------------------------------------------------- control box, original geometry, Query Edit

SCENE_PROPS = ("surfcore_transformer_auto_update", "surfcore_transformer_show_original", "surfcore_transformer_show_all",
               "surfcore_transformer_sampling_density", "surfcore_transformer_max_samples", "surfcore_transformer_mesh_output",
               "surfcore_transformer_trim_shrink", "surfcore_transformer_scale_tangent", "surfcore_transformer_roi",
               "surfcore_transformer_draw_sampling", "surfcore_transformer_draw_clamp",
               "surfcore_transformer_fitting_objective", "surfcore_transformer_boundary", "surfcore_transformer_min_degree",
               "surfcore_transformer_min_spans", "surfcore_transformer_fitting_effort", "surfcore_transformer_effort_value")
NURBS_PROPS = SCENE_PROPS[-6:]


def draw_options(lay, context, title=False, nurbs=True):
    """Alias' Transformer Rig control box (scene settings): Go while Auto Update is off, Number of Samples and Status of the rig."""
    sc_ = context.scene
    if title:
        lay.label(text="Transformer Rig", icon='MOD_MESHDEFORM')
    for p in SCENE_PROPS:
        if p in NURBS_PROPS:
            continue
        lay.prop(sc_, p)
    rig = current(context)
    if rig is not None and nurbs:                     # NURBS Control: the current rig's (Transformer Rig's options have their own)
        col = lay.column(align=True)
        col.label(text="NURBS Control")
        col.prop(sc_, "surfcore_transformer_fitting_objective", text="")
        col.prop(sc_, "surfcore_transformer_min_degree")
        col.prop(sc_, "surfcore_transformer_min_spans")
        if sc_.surfcore_transformer_fitting_objective == "ADAPTIVE":
            col.prop(sc_, "surfcore_transformer_fitting_effort")
            if sc_.surfcore_transformer_fitting_effort == "CUSTOM":
                col.prop(sc_, "surfcore_transformer_effort_value")
        else:
            col.prop(sc_, "surfcore_transformer_boundary")
    if rig is not None:
        ns, status = _stats.get(rig.name, (0, "Waiting for Go" if rig.name in _waiting else ""))
        lay.label(text=f"Number of Samples: {ns}")
        if status:
            lay.label(text=f"Status: {status}")
    if not auto_update(sc_):
        lay.operator("surfcore.transformer_rig_go")
    _menus_for(lay, context.view_layer.objects.active)


def _menus_for(lay, ob):
    """Alias' right-click menus of a target or constraint, as plain menus."""
    rig = rig_of(ob)
    if rig is None or ob is rig:
        return
    d = data(rig)
    if ob.name in d["flexible"] or ob.name in d["rigid"]:
        lay.menu(SURFCORE_MT_transformer_target.bl_idname)
    elif ob.name in d["constraints"]:
        lay.menu(SURFCORE_MT_transformer_constraint.bl_idname)


class SURFCORE_MT_transformer_target(bpy.types.Menu):
    """Alias' right-click menu of a Transformer Rig target: rigid modes, flexible"""
    bl_idname = "SURFCORE_MT_transformer_target"
    bl_label = "Transformer Rig Target"

    def draw(self, context):
        lay = self.layout
        lay.operator_context = 'EXEC_DEFAULT'
        for mode, name, _desc in RIGID_MODES:
            lay.operator(SURFCORE_OT_transformer_rig_rigid.bl_idname, text=name).mode = mode
        lay.operator(SURFCORE_OT_transformer_rig_flexible.bl_idname, text="Flexible")
        lay.operator(SURFCORE_OT_transformer_rig_remove.bl_idname)


class SURFCORE_MT_transformer_constraint(bpy.types.Menu):
    """Alias' right-click menu of a Transformer Rig constraint: its continuity"""
    bl_idname = "SURFCORE_MT_transformer_constraint"
    bl_label = "Transformer Rig Constraint"

    def draw(self, context):
        lay = self.layout
        lay.operator_context = 'EXEC_DEFAULT'
        lay.operator(SURFCORE_OT_transformer_rig_remove.bl_idname, text="Remove")          # (Alias 2027.1's order)
        for cont, name, _desc in reversed(CONTINUITY):
            lay.operator(SURFCORE_OT_transformer_rig_constraint.bl_idname, text=name).continuity = cont


def _context_menu(self, context):
    """Blender's object context menu (right click) on a part of a rig: Alias' menus."""
    ob = context.view_layer.objects.active
    if ob is not None and rig_of(ob) is not None and not is_rig(ob):
        self.layout.separator()
        _menus_for(self.layout, ob)


def draw_control(layout, context):
    """The control box at the top of the Surfacing sidebar while a rig or a part of one is active. True when drawn."""
    if rig_of(context.view_layer.objects.active) is None:
        return False
    draw_options(layout.box(), context, title=True)
    return True


def _members():
    """{name of a rig or a part of one: rig name} (built again when the rig data or the file changes)."""
    key = (bpy.data.filepath, len(bpy.data.objects))
    if _index.get("mkey") != key or _index.get("members") is None:
        m = {}
        for r in rigs():
            try:
                m.update({n: r.name for n in parts(data(r))})
            except (TypeError, ValueError, KeyError):
                continue
            m[r.name] = r.name
        _index["mkey"], _index["members"] = key, m
    return _index["members"]


def rig_of(ob):
    """The rig `ob` is or belongs to, else None."""
    if ob is None:
        return None
    if is_rig(ob):
        return ob
    try:
        r = bpy.data.objects.get(_members().get(ob.name, ""))
    except ReferenceError:
        return None
    return r if is_rig(r) and ob.name in parts(data(r)) else None


def reopen(context, ob):
    """Query Edit on a target, modifier or constraint (Alias: "click any target geometry"): its rig picked and active, so its
    control box and toolbox work on it again. True when there is one."""
    rig = rig_of(ob)
    if rig is None:
        return False
    from . import remember_selection
    for o in context.selected_objects:
        o.select_set(False)
    if rig.name in context.view_layer.objects:
        rig.select_set(True)
        context.view_layer.objects.active = rig
    remember_selection(context.view_layer)
    return True


def show_original(scene):
    return bool(setting("show_original", False, scene) or setting("show_all", False, scene))


def hide_changed(scene):
    """Show Original Geometry (without Show All): the changed targets hidden while the originals are drawn; else shown again."""
    from . import display_child
    hide = bool(setting("show_original", False, scene)) and not setting("show_all", False, scene)
    for r in [o for o in scene.objects if is_rig(o)]:
        for n in targets(data(r)):
            t = bpy.data.objects.get(n)
            for o in (t, display_child(t) if t is not None else None):
                if o is not None and o.name in bpy.context.view_layer.objects and o.hide_get() != hide:
                    o.hide_set(hide)


_lines = {}                   # rig name: (its stored text, polylines of the targets before the rig)


def original_lines(rig):
    from .latticerig import polylines
    raw = rig[KEY]
    hit = _lines.get(rig.name)
    if hit is None or hit[0] != raw:
        d = data(rig)
        whole = {n: ["S", v[0]] for n, v in d.get("shrunk", {}).items()}         # trim-shrunk: the whole surface as it was
        shapes = [whole.get(n, v) for n, v in d["flexible"].items()] + [v[:2] for v in d["rigid"].values()]
        hit = _lines[rig.name] = (raw, polylines([v for v in shapes if v[0] != "M"]), _mesh_edges(d))
    return hit[1]


def _mesh_edges(d):
    """The mesh targets before the rig as pairs of points (one list of line ends)."""
    out = []
    for n, v in list(d["flexible"].items()) + list(d["rigid"].items()):
        o = bpy.data.objects.get(n)
        if v[0] == "M" and o is not None and o.type == 'MESH':
            V = _world_of(n, "M", v[1])
            E = np.empty(2 * len(o.data.edges), np.int32)
            o.data.edges.foreach_get("vertices", E)
            if len(V) == len(o.data.vertices):
                out.append(V[E.astype(int)])
    return np.vstack(out) if out else np.zeros((0, 3))


_draw = {"handler": None, "labels": None}
LABEL_RGBA = (0.85, 0.05, 0.05, 1.0)       # Alias' red
CLAMPER_RGBA = (1.0, 0.25, 0.85, 1.0)      # and its pink clamp points


SAMPLE_RGBA = {"modifier": (0.0, 0.0, 0.0, 1.0), "constraint": (0.0, 0.0, 0.0, 1.0), "clamper": (1.0, 0.4, 0.8, 1.0),
               "rigid": (0.0, 0.0, 0.0, 1.0), "box": (0.6, 0.6, 0.6, 1.0)}   # (as Alias 2027.1; the box is Surfcore's)
MOVE_RGBA = (0.95, 0.75, 0.2, 1.0)         # Alias' yellow lines from the modifiers' samples to where they went
RIGID_RGBA = (0.4, 0.95, 0.05, 1.0)        # Alias' green: rigid targets' labels, lines from the samples to where they went
CLAMP_RGBA = ((0.3, 0.9, 0.3, 1.0), (0.95, 0.15, 0.15, 1.0))   # Alias' help: green free, red clamped


def _draw_points(scene, obs):
    """Draw Modifier Sampling and Draw Clamp Visualization: dots at the samples and at the targets' CVs."""
    sampling, clamp = setting("draw_sampling", False, scene), setting("draw_clamp", False, scene)
    if not (sampling or clamp):
        return
    sh = gpu.shader.from_builtin('POINT_UNIFORM_COLOR')
    gpu.state.depth_test_set('NONE')
    gpu.state.point_size_set(6.0)
    for ob in obs:
        if sampling:
            for key, P in _sample_view.get(ob.name, {}).items():
                if len(P):
                    sh.uniform_float("color", SAMPLE_RGBA[key])
                    batch_for_shader(sh, 'POINTS', {"pos": [tuple(map(float, p)) for p in P]}).draw(sh)
            for (Q, W), rgba in ((_moves.get(ob.name, ((), ())), MOVE_RGBA), (_sample_lines.get(ob.name, ((), ())), RIGID_RGBA)):
                if not len(Q):
                    continue
                line = gpu.shader.from_builtin('UNIFORM_COLOR')
                line.uniform_float("color", rgba)
                batch_for_shader(line, 'LINES', {"pos": [tuple(map(float, x)) for p, m in zip(Q, W) for x in (p, p + m)]}).draw(line)
        if clamp and data(ob).get("roi", False):
            for n in data(ob)["flexible"]:
                P, keep = _clamp_view.get(n, (None, None))
                for flag in (False, True):
                    if P is not None and (keep == flag).any():
                        sh.uniform_float("color", CLAMP_RGBA[flag])
                        batch_for_shader(sh, 'POINTS', {"pos": [tuple(map(float, p)) for p in P[keep == flag]]}).draw(sh)
    gpu.state.point_size_set(1.0)


def _draw_stress(obs):
    """Alias' red arrow, pointing to where the stress is largest."""
    from .objeditman import view_axis
    from .rigstress import arrows
    toward = view_axis(bpy.context.region_data)
    sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    vp = gpu.state.viewport_get()
    gpu.state.depth_test_set('NONE')
    for ob in obs:
        sh.uniform_float("viewportSize", (vp[2], vp[3]))
        sh.uniform_float("lineWidth", 2.0)
        sh.uniform_float("color", LABEL_RGBA)
        P = arrows(_stress[ob.name], toward)
        batch_for_shader(sh, 'LINES', {"pos": [tuple(map(float, p)) for p in P]}).draw(sh)


def constraint_labels(rig):
    """Alias' labels on a rig's constraints: [("Pos" or "Tan", the middle of the constraint)]."""
    out = []
    for name, (kind, T, cont) in ((n, c[:3]) for n, c in data(rig)["constraints"].items()):
        ob = bpy.data.objects.get(name) or bpy.data.objects.get(name.rpartition("|")[0])         # (an edge: "surface|edge")
        if ob is not None and ob.visible_get():
            out.append(("Tan" if cont == "TANGENT" else "Pos", samples(kind, T, [0.5] if kind == "C" else [(0.5, 0.5)])[0][0]))
    return out


def _rough(ob):
    """World points that tell where a target is, quickly (for every redraw): a mesh's box, else the CVs."""
    if is_mesh_target(ob):
        M = np.array(ob.matrix_world, dtype=float)
        return np.array(ob.bound_box, dtype=float) @ M[:3, :3].T + M[:3, 3]
    return _world_of(ob.name, *_target_tuple(ob))


def rig_labels(rig):
    """Every label of a rig as Alias draws them: [(text, point, colour)]: constraints Pos / Tan, rigid groups Rigid(n), clamp points."""
    d = data(rig)
    out = [(text, p, LABEL_RGBA) for text, p in constraint_labels(rig)] + [("Max stress", p, LABEL_RGBA) for p, _m, _l in _stress.get(rig.name, ())]
    if not as_alias(d):
        return out
    for g, (_mode, names) in rigid_groups(d).items():
        P = [_rough(bpy.data.objects[n]) for n in names if n in bpy.data.objects and bpy.data.objects[n].visible_get()]
        if P and isinstance(g, int):
            out.append((f"Rigid({g})", np.vstack(P).mean(axis=0), RIGID_RGBA))
    return out + [("+ Clamp", P[0], CLAMPER_RGBA) for P in d["clampers"].values()]


def _draw_labels():
    try:
        context = bpy.context
        rig = current(context)
        if rig is None:
            return
        labels = rig_labels(rig)
        region, rv3d = context.region, context.region_data
    except (AttributeError, ReferenceError, KeyError):
        return
    if not labels:
        return
    import blf
    from mathutils import Vector
    from .viewmath import location_3d_to_region_2d
    blf.size(0, 14 * context.preferences.system.ui_scale)
    for text, p, colour in labels:
        q = location_3d_to_region_2d(region, rv3d, Vector(tuple(map(float, p))))
        if q is not None:
            off = blf.dimensions(0, "+") if text[0] == "+" else (0, 0)       # (the cross of a clamp point sits on it)
            blf.color(0, *colour)
            blf.position(0, q[0] - off[0] / 2, q[1] - off[1] / 2, 0)
            blf.draw(0, text)


def _draw_view():
    try:
        scene = bpy.context.scene
        obs = in_scene(scene, KEY)
        if obs:
            _draw_points(scene, obs)
            _draw_stress([o for o in obs if o.name in _stress])
        if not show_original(scene):
            return
    except (AttributeError, ReferenceError):
        return
    if not obs:
        return
    from .latticerig import ORIG_RGBA
    gpu.state.depth_test_set('NONE')
    gpu.state.blend_set('ALPHA')
    sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    vp = gpu.state.viewport_get()
    sh.uniform_float("viewportSize", (vp[2], vp[3]))
    sh.uniform_float("lineWidth", 1.0)
    sh.uniform_float("color", ORIG_RGBA)
    for ob in obs:
        for line in original_lines(ob):
            pos = [tuple(map(float, p)) for p in line]
            batch_for_shader(sh, 'LINES', {"pos": [q for a, b in zip(pos, pos[1:]) for q in (a, b)]}).draw(sh)
        pairs = _lines[ob.name][2]
        if len(pairs):
            batch_for_shader(sh, 'LINES', {"pos": [tuple(map(float, p)) for p in pairs]}).draw(sh)
    gpu.state.blend_set('NONE')


def _redraw(context):
    for area in context.window.screen.areas if context.window else ():
        if area.type == 'VIEW_3D':
            area.tag_redraw()


def _shown_changed(scene, context):
    hide_changed(scene)
    _redraw(context)


def _roi_get(scene):
    """Region of Interest of the current rig (with no rig: on, as a new rig gets it)."""
    try:
        rig = current(bpy.context)
    except Exception:
        rig = None
    return True if rig is None else bool(data(rig).get("roi", False))


def _roi_set(scene, value):
    """Region of Interest of the current rig; the rig follows (Auto Update) or waits for Go."""
    try:
        rig = current(bpy.context)
    except Exception:
        rig = None
    if rig is None:
        return
    d = data(rig)
    if bool(d.get("roi", False)) == bool(value):
        return
    d["roi"] = bool(value)
    _save(rig, d)
    _sampling_changed(scene, bpy.context)


def _current_rig():
    try:
        return current(bpy.context)
    except Exception:
        return None


def _rig_get(key, default):
    """A NURBS Control setting of the current rig (with no rig: what a new rig gets)."""
    rig = _current_rig()
    return default if rig is None else data(rig).get(key, default)


def _rig_put(key, value):
    """A NURBS Control setting of the current rig changed; the rig follows (Auto Update) or waits for Go."""
    rig = _current_rig()
    if rig is None:
        return
    d = data(rig)
    if d.get(key) == value:
        return
    d[key] = value
    _save(rig, d)
    _sampling_changed(bpy.context.scene, bpy.context)


def _degree_key():
    return "min_degree_adaptive" if _rig_get("objective", "EXPLICIT") == "ADAPTIVE" else "min_degree"


def _nurbs_props(S):
    """Alias' NURBS Control in the control box: settings of the current rig (as Region of Interest)."""
    names = [i[0] for i in OBJECTIVES]
    S.surfcore_transformer_fitting_objective = EnumProperty(
        name="Fitting Objective", items=OBJECTIVES,
        get=lambda _s: names.index(_rig_get("objective", "EXPLICIT")), set=lambda _s, i: _rig_put("objective", names[i]),
        description="The current rig's fitting of the changed targets back to NURBS (rigs saved before: Hull Shape)")
    S.surfcore_transformer_boundary = BoolProperty(
        name="Boundary", get=lambda _s: bool(_rig_get("boundary", True)), set=lambda _s, v: _rig_put("boundary", bool(v)),
        description="Hull Shape: the fitting is optimized for patch boundaries (the edges fitted by themselves)")
    S.surfcore_transformer_min_degree = bpy.props.IntVectorProperty(
        name="Minimum Degree", size=2, min=1, max=9,
        get=lambda _s: tuple(_rig_get(_degree_key(), [MIN_DEGREE_ADAPTIVE if _degree_key() != "min_degree" else MIN_DEGREE_EXPLICIT] * 2)),
        set=lambda _s, v: _rig_put(_degree_key(), [int(v[0]), int(v[1])]),
        description="Minimum Degree (u, v) of the targets after the rig (Hull Shape and Accurate each keep their own: 3 and 5)")
    S.surfcore_transformer_min_spans = bpy.props.IntVectorProperty(
        name="Minimum Spans", size=2, min=1, max=64,
        get=lambda _s: tuple(_rig_get("min_spans", [1, 1])), set=lambda _s, v: _rig_put("min_spans", [int(v[0]), int(v[1])]),
        description="Minimum Spans (u, v): if necessary, existing spans are subdivided")
    efforts = [i[0] for i in EFFORTS]
    S.surfcore_transformer_fitting_effort = EnumProperty(
        name="Fitting Effort", items=EFFORTS,
        get=lambda _s: efforts.index(_rig_get("effort", "HIGH")), set=lambda _s, i: _rig_put("effort", efforts[i]),
        description="Accurate: the larger the effort, the tighter the gap between surfaces (more spans) and the longer a modification takes")
    S.surfcore_transformer_effort_value = FloatProperty(
        name="Effort", min=1.0, max=5.0,
        get=lambda _s: float(_rig_get("effort_value", 3.0)), set=lambda _s, v: _rig_put("effort_value", float(v)),
        description="Custom Fitting Effort: 1 = 1 mm, ten times tighter per step (Surfcore's scale)")


def _sampling_changed(scene, context):
    """Any change in the control box updates the rigs (Auto Update) or waits for Go."""
    for r in [o for o in scene.objects if is_rig(o)]:
        if auto_update(scene, r):
            try:
                apply(r)
            except Exception as e:
                print(f"surfcore: transformer rig update failed: {e!r}")
        else:
            _waiting.add(r.name)
    _redraw(context)


def _max_samples_get(scene):
    rig = _current_rig()
    return NEW_MAX_SAMPLES if rig is None else rig_max_samples(data(rig), scene)


def _density_get(scene):
    rig = _current_rig()
    return NEW_DENSITY if rig is None else rig_density(data(rig), scene)


def _scene_props():
    S = bpy.types.Scene
    S.surfcore_transformer_auto_update = BoolProperty(
        name="Auto Update", get=lambda _s: auto_update(_s), set=lambda _s, v: _rig_put("auto_update", bool(v)),
        description="The current rig's setting: any change updates the targets at once; off: they wait for Go (off for new rigs, "
                    "as Alias; rigs made before v0.449.0 keep the scene's setting, on by default)")
    S.surfcore_transformer_show_original = BoolProperty(name="Show Original Geometry", default=False, update=_shown_changed,
                                                        description="The geometry as it was before the Transformer Rig")
    S.surfcore_transformer_show_all = BoolProperty(name="Show All Geometry", default=False, update=_shown_changed,
                                                   description="Both the original and the deformed geometry")
    S.surfcore_transformer_sampling_density = FloatProperty(
        name="Sampling Density", min=0.1, max=10.0, get=_density_get, set=lambda _s, v: _rig_put("density", float(v)),
        description="The current rig's number of samples on the modifiers and constraints, spread evenly by the size of the whole rig "
                    "(0.5 for new rigs, as Alias; rigs made before keep their samples per span and the scene's setting, 1 by default)")
    S.surfcore_transformer_max_samples = IntProperty(
        name="Maximum Number of Samples", min=4, max=5000, get=_max_samples_get, set=lambda _s, v: _rig_put("max_samples", int(v)),
        description="The current rig's most samples used on one modifier or constraint, the rest dropped evenly (1000 for new rigs, "
                    "as Alias; rigs made before v0.449.0 keep the scene's setting, 400 by default)")
    S.surfcore_transformer_mesh_output = BoolProperty(name="Mesh Output", default=False,
                                                      description="Commit gives the NURBS targets as meshes (tessellated)")
    S.surfcore_transformer_trim_shrink = BoolProperty(
        name="Apply Trim-Shrink to Output", default=False, update=_sampling_changed,
        description="Trimmed target surfaces are cut down to their trim's box before any shape change (Alias' default is not in the help)")
    S.surfcore_transformer_scale_tangent = FloatProperty(
        name="Scale Tangent", default=0.0, min=0.0, max=1.0, update=_sampling_changed,
        description="Alias' Warp Control: zero gives tangent continuity at the tangential constraints; here the warp's slope there is "
                    "this times the slope it has with positional continuity (1: as positional; Alias' rule is not known)")
    S.surfcore_transformer_roi = BoolProperty(
        name="Region of Interest", get=_roi_get, set=_roi_set,
        description="The current rig's setting (on for new rigs, as Alias; rigs made before v0.448.0 keep it off). Alias: the "
                    "constraints delimit a region of interest, parts of the targets outside it are clamped (they will not move). "
                    "Here: what is reached from the modifiers without crossing a constraint; off: the whole target follows")
    S.surfcore_transformer_draw_sampling = BoolProperty(
        name="Draw Modifier Sampling", default=False, update=lambda _s, c: _redraw(c),
        description="Visualize the sampling of the modifiers and constraints (dots: modifiers and constraints black, clampers "
                    "pink, the box corners grey; off, as Alias 2027.1)")
    S.surfcore_transformer_draw_clamp = BoolProperty(
        name="Draw Clamp Visualization", default=True, update=lambda _s, c: _redraw(c),
        description="Draws the clamp regions: the targets' CVs red where clamped (outside the region of interest), green where "
                    "free (on, as Alias 2027.1)")
    _nurbs_props(S)


CLASSES = (SURFCORE_OT_transformer_rig, SURFCORE_OT_transformer_rig_flexible, SURFCORE_OT_transformer_rig_rigid,
           SURFCORE_OT_transformer_rig_free_modifier, SURFCORE_OT_transformer_rig_predefined_modifier,
           SURFCORE_OT_transformer_rig_constraint, SURFCORE_OT_transformer_rig_clamper, SURFCORE_OT_transformer_rig_remove,
           SURFCORE_OT_transformer_rig_go, SURFCORE_OT_transformer_rig_revert, SURFCORE_OT_transformer_rig_commit,
           SURFCORE_MT_transformer_target, SURFCORE_MT_transformer_constraint)


def register():
    from .prompts import PICKS, prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c) if c.bl_idname in PICKS else c)
    _scene_props()
    bpy.types.VIEW3D_MT_object_context_menu.append(_context_menu)
    if _draw["handler"] is None:
        _draw["handler"] = bpy.types.SpaceView3D.draw_handler_add(_draw_view, (), 'WINDOW', 'POST_VIEW')
        _draw["labels"] = bpy.types.SpaceView3D.draw_handler_add(_draw_labels, (), 'WINDOW', 'POST_PIXEL')


def unregister():
    for key, h in list(_draw.items()):
        if h is not None:
            try:
                bpy.types.SpaceView3D.draw_handler_remove(h, 'WINDOW')
            except ValueError:
                pass
            _draw[key] = None
    bpy.types.VIEW3D_MT_object_context_menu.remove(_context_menu)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
    for p in SCENE_PROPS:
        if hasattr(bpy.types.Scene, p):
            delattr(bpy.types.Scene, p)
