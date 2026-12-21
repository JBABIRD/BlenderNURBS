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
and constraints' shapes when added. The deformation is a plain space warp, NOT compared with Alias (the help does not say how
Alias spreads the change): the displacement of space is the smoothest (triharmonic, r^3 kernel, plus an affine part) field that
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

Not built: Fitting Objective / Effort (the help: "optimizes fitting for hull shape / for accuracy", "the larger the number,
the tighter the gap": no rule or values), Stress, the sample and clamp drawing, Show Pick Mask (the help does not say what
it masks), clampers in the region of interest.
"""
import json
import sys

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
CONTINUITY = [("POSITION", "Position", "The constrained parts stay where they are"),
              ("TANGENT", "Tangent", "The constrained parts stay where they are, with their tangents")]
CURVE_SAMPLES = 4             # samples per span of a curve at Sampling Density 1 (Alias' default is not known)
SURFACE_SAMPLES = 3           # per span and direction of a surface
MIN_CURVE, MIN_SURFACE = 32, 8   # at least so many intervals along a curve, along each direction of a surface
MAX_SAMPLES = 400             # Maximum Number of Samples' default: per modifier or constraint, the rest dropped evenly


def is_rig(ob):
    return ob is not None and KEY in ob


def data(ob):
    return json.loads(ob[KEY])


def _save(ob, d):
    ob[KEY] = json.dumps(d)
    _index["key"] = _index["mkey"] = None


def rigs():
    return [o for o in bpy.data.objects if KEY in o]


def current(context):
    """The rig the toolbox works on: the active object if it is a rig or a part of one, else the newest rig."""
    act = context.view_layer.objects.active
    if is_rig(act):
        return act
    if act is not None:
        for r in rigs():
            if act.name in parts(data(r)):
                return r
    found = rigs()
    return found[-1] if found else None


def parts(d):
    """Names of every object in the rig."""
    names = set(d["flexible"]) | set(d["rigid"]) | set(d["free"]) | set(d["constraints"]) | set(d["clampers"])
    for a, b in d["predefined"]:
        names |= {a, b}
    return names


# --------------------------------------------------------------------------- samples

def _tuple(ob):
    from .latticerig import _tuple_of
    return _tuple_of(ob)


def setting(name, default, scene=None):
    """A control box setting (scene property surfcore_transformer_<name>)."""
    try:
        return getattr(scene or bpy.context.scene, "surfcore_transformer_" + name, default)
    except AttributeError:
        return default


def auto_update(scene=None):
    return bool(setting("auto_update", True, scene))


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


def _as(kind, T):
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
        _write_tuple(o, kind, T, P)
        return
    from .meshcore import to_local
    L = np.array(T, dtype=float).reshape(-1, 3)
    if P is not None:
        move = np.ones(len(L), bool) if keep is None else ~keep
        if len(P) == len(L) and move.any():
            L[move] = to_local(o, np.asarray(P, float)[move])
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
        P, fr = samples(kind, T, density=density)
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
    out = [samples(kind, T, density=density)[0] for kind, T in d["free"].values()]
    for a, _b in d["predefined"]:
        oa = bpy.data.objects.get(a)
        if oa is not None:
            out.append(samples(*_tuple(oa), density=density)[0])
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


def outside(d, kind, T, ob=None, density=None, most=None):
    """Region of Interest: a mask of the target's CVs (a mesh's vertices) outside the region, which keep their place."""
    density = float(setting("sampling_density", 1.0)) if density is None else density
    most = int(setting("max_samples", MAX_SAMPLES)) if most is None else most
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


# --------------------------------------------------------------------------- the warp

def _dedupe(X, D, eps):
    """Value samples closer than eps to an earlier one dropped (the first wins: constraints come first)."""
    keep = []
    for i, x in enumerate(X):
        if not keep or np.min(np.linalg.norm(X[keep] - x, axis=1)) > eps:
            keep.append(i)
    return X[keep], D[keep]


def solve_warp(C, D, G, eps=1e-9, J=None):
    """The smoothest displacement field (r^3 kernel, affine part) with value D at the points C and no change of slope at the
    points G (Hermite conditions; J: else these slopes, (m, 3, 3) with J[j, l] the change along axis l). Returns the field as a
    function of an (n, 3) array."""
    C, D = _dedupe(np.asarray(C, float).reshape(-1, 3), np.asarray(D, float).reshape(-1, 3), eps)
    G = np.asarray(G, float).reshape(-1, 3)
    n, m = len(C), len(G)
    N = n + 3 * m + 4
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
    sol = np.linalg.lstsq(A, rhs, rcond=1e-12)[0]
    a, b, aff = sol[:n], sol[n:n + 3 * m].reshape(m, 3, 3), sol[n + 3 * m:]

    def field(X):
        X = np.asarray(X, float).reshape(-1, 3)
        out = np.linalg.norm(X[:, None, :] - C[None], axis=2) ** 3 @ a
        if m:
            dXG = X[:, None, :] - G[None]
            r = np.linalg.norm(dXG, axis=2)
            out += -3.0 * np.einsum("km,kml,mlc->kc", r, dXG, b)
        return out + X @ aff[:3] + aff[3]
    return field


def box_corners(P):
    """The corners of a box twice the size of the points' bounding box, about its middle (Alias' eight tangent points)."""
    lo, hi = P.min(axis=0), P.max(axis=0)
    mid, half = (lo + hi) / 2, (hi - lo)              # half the doubled box: the box's whole size
    return np.array([mid + half * (2 * np.array(s) - 1) for s in np.ndindex(2, 2, 2)])


def rig_field(d, density=None, most=None, scale=None):
    """The rig's displacement field now: (field, number of samples), or (None, 0) without modifiers. density, most, scale:
    Sampling Density, Maximum Number of Samples and Scale Tangent (None: the scene's settings)."""
    density = float(setting("sampling_density", 1.0)) if density is None else density
    most = int(setting("max_samples", MAX_SAMPLES)) if most is None else most
    vals_c, vals_d, slopes, every = [], [], [], []
    for name, (kind, T, cont) in d["constraints"].items():
        P = _thin(samples(kind, T, density=density)[0], most)
        vals_c.append(P)
        vals_d.append(np.zeros_like(P))
        if cont == "TANGENT":
            slopes.append(P)
        every.append(P)
    for name, P in d["clampers"].items():
        P = np.array(P, dtype=float).reshape(-1, 3)
        vals_c.append(P)
        vals_d.append(np.zeros_like(P))
        every.append(P)
    moved = 0
    for name, (kind, T) in d["free"].items():
        ob = bpy.data.objects.get(name)
        P0, fr = samples(kind, T, density=density)
        if ob is None:
            continue
        k2, T2 = _tuple(ob)
        P1 = samples(k2, T2, fr)[0] if k2 == kind else P0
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
        P0, fr = samples(ka, Ta, density=density)
        P1 = samples(kb, Tb, fr)[0]
        idx = np.linspace(0, len(P0) - 1, min(len(P0), most)).round().astype(int)
        vals_c.append(P0[idx])
        vals_d.append(P1[idx] - P0[idx])
        every.append(P0)
        moved += 1
    if not moved:
        return None, 0
    for n, v in list(d["flexible"].items()) + list(d["rigid"].items()):
        every.append(_world_of(n, v[0], v[1]))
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
        if not roi:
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
    for n, (kind, T, mode) in d["rigid"].items():
        o = bpy.data.objects.get(n)
        if o is None:
            continue
        P = _world_of(n, kind, T)
        _put(o, kind, T, None if field is None else rigid_motion(P, P + field(P), mode))
    return ns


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
        if is_rig(rig) and not auto_update():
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
        if setting("show_original", False, context.scene) and not setting("show_all", False, context.scene):
            hide_changed(context.scene)               # new targets hidden too
        if not auto_update(context.scene) and not self.go:
            _waiting.add(rig.name)
            _stats[rig.name] = (_stats.get(rig.name, (0, ""))[0], "Waiting for Go")
            self.report({'INFO'}, f"{self.bl_label}: {what}; Auto Update is off: Go updates the targets")
            return {'FINISHED'}
        try:
            ns = apply(rig)
        except Exception as e:                    # e.g. a singular set of samples
            self.report({'WARNING'}, f"{self.bl_label}: the rig could not be evaluated ({e})")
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
                                          "follow the rig (Alias' default is not known)")
    min_degree_v: IntProperty(name="Minimum Degree V", default=3, min=1, max=9)
    min_spans_u: IntProperty(name="Minimum Spans U", default=1, min=1, max=64,
                             description="Alias' NURBS Control: every span of the targets is split evenly into the fewest "
                                         "equal parts giving at least this many")
    min_spans_v: IntProperty(name="Minimum Spans V", default=1, min=1, max=64)

    def draw(self, context):
        lay = self.layout
        for p in ("min_degree_u", "min_degree_v", "min_spans_u", "min_spans_v"):
            lay.prop(self, p)
        draw_options(lay, context)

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
             "min_spans": [self.min_spans_u, self.min_spans_v], "roi": True}
        _save(rig, d)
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
                kind, T, _mode = d["rigid"].pop(o.name)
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
        for o in obs:
            if o.name in d["flexible"]:
                kind, T = d["flexible"].pop(o.name)
            elif o.name in d["rigid"]:
                kind, T = d["rigid"][o.name][:2]
            else:
                kind, T = _target_tuple(o)
            d["rigid"][o.name] = [kind, T, self.mode]
        return self._done(context, rig, d, f"{len(obs)} rigid target(s)")


class SURFCORE_OT_transformer_rig_free_modifier(_Tool, bpy.types.Operator):
    """Add Free Modifiers (Alias): curves or surfaces that shape the targets; move or edit them afterwards"""
    bl_idname = "surfcore.transformer_rig_free_modifier"
    bl_label = "Add Free Modifiers"

    def execute(self, context):
        rig = self._rig(context)
        if rig is None:
            return {'CANCELLED'}
        d = data(rig)
        obs = [o for o in _cv_targets(_picked(context)) if o.name not in parts(d)]
        if not obs:
            self.report({'INFO'}, "Add Free Modifiers: pick curves or surfaces that are not in the rig")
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
        obs = [o for o in _cv_targets(_picked(context)) if o.name not in parts(d)]
        if len(obs) < 2:
            self.report({'INFO'}, "Add Predefined Modifiers: pick the origin and then the destination of each pair")
            return {'CANCELLED'}
        pairs = [(a.name, b.name) for a, b in zip(obs[0::2], obs[1::2]) if _tuple(a)[0] == _tuple(b)[0]]
        d["predefined"] += [list(p) for p in pairs]
        return self._done(context, rig, d, f"{len(pairs)} predefined modifier pair(s)")


class SURFCORE_OT_transformer_rig_constraint(_Tool, bpy.types.Operator):
    """Add Constraints (Alias): curves or surfaces where the targets must not change; they delimit the modification"""
    bl_idname = "surfcore.transformer_rig_constraint"
    bl_label = "Add Constraints"
    continuity: EnumProperty(name="Continuity", items=CONTINUITY, default="TANGENT",
                             description="Alias: continuity along a constraint, positional or tangential (the default)")

    def execute(self, context):
        rig = self._rig(context)
        if rig is None:
            return {'CANCELLED'}
        d = data(rig)
        obs = [o for o in _cv_targets(_picked(context)) if o.name not in parts(d) or o.name in d["constraints"]]
        if not obs:
            self.report({'INFO'}, "Add Constraints: pick curves or surfaces")
            return {'CANCELLED'}
        for o in obs:
            kind, T = d["constraints"][o.name][:2] if o.name in d["constraints"] else _tuple(o)
            d["constraints"][o.name] = [kind, T, self.continuity]
        return self._done(context, rig, d, f"{len(obs)} constraint(s)")


class SURFCORE_OT_transformer_rig_clamper(_Tool, bpy.types.Operator):
    """Add Clampers (Alias): hints for the regions that must not change; here the picked points, curves or surfaces hold
    the space where they are"""
    bl_idname = "surfcore.transformer_rig_clamper"
    bl_label = "Add Clampers"

    def execute(self, context):
        rig = self._rig(context)
        if rig is None:
            return {'CANCELLED'}
        d = data(rig)
        obs = [o for o in _picked(context) if o.name not in parts(d)]
        if not (d["constraints"] and (d["flexible"] or d["rigid"])):      # Alias: only with targets and constraints
            self.report({'INFO'}, "Add Clampers: the rig needs targets and constraints first")
            return {'CANCELLED'}
        if not obs:
            self.report({'INFO'}, "Add Clampers: pick points, curves or surfaces outside the region to change")
            return {'CANCELLED'}
        for o in obs:
            d["clampers"][o.name] = _thin(_points_of(o)).tolist()
        return self._done(context, rig, d, f"{len(obs)} clamper(s)")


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
        names = {o.name for o in _picked(context)} & parts(d)
        if not names:
            self.report({'INFO'}, "Remove From Rig: pick parts of the rig")
            return {'CANCELLED'}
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
               "surfcore_transformer_trim_shrink", "surfcore_transformer_scale_tangent", "surfcore_transformer_roi")


def draw_options(lay, context, title=False):
    """Alias' Transformer Rig control box (scene settings): Go while Auto Update is off, Number of Samples and Status of the rig."""
    sc_ = context.scene
    if title:
        lay.label(text="Transformer Rig", icon='MOD_MESHDEFORM')
    for p in SCENE_PROPS:
        lay.prop(sc_, p)
    rig = current(context)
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
        for cont, name, _desc in CONTINUITY:
            lay.operator(SURFCORE_OT_transformer_rig_constraint.bl_idname, text=name).continuity = cont
        lay.operator(SURFCORE_OT_transformer_rig_remove.bl_idname)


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


_draw = {"handler": None}


def _draw_view():
    try:
        scene = bpy.context.scene
        if not show_original(scene):
            return
        obs = [o for o in scene.objects if is_rig(o)]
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


def _sampling_changed(scene, context):
    """Any change in the control box updates the rigs (Auto Update) or waits for Go."""
    for r in [o for o in scene.objects if is_rig(o)]:
        if auto_update(scene):
            try:
                apply(r)
            except Exception as e:
                print(f"surfcore: transformer rig update failed: {e!r}")
        else:
            _waiting.add(r.name)
    _redraw(context)


def _scene_props():
    S = bpy.types.Scene
    S.surfcore_transformer_auto_update = BoolProperty(
        name="Auto Update", default=True,
        description="Any change updates the targets at once (as Lattice Rig's; Alias' default is not in the help); off: they wait for Go")
    S.surfcore_transformer_show_original = BoolProperty(name="Show Original Geometry", default=False, update=_shown_changed,
                                                        description="The geometry as it was before the Transformer Rig")
    S.surfcore_transformer_show_all = BoolProperty(name="Show All Geometry", default=False, update=_shown_changed,
                                                   description="Both the original and the deformed geometry")
    S.surfcore_transformer_sampling_density = FloatProperty(
        name="Sampling Density", default=1.0, min=0.1, max=10.0, update=_sampling_changed,
        description="The number of samples on the modifier and constraint geometry: 1 = 4 per span of a curve (at least 32), "
                    "3 per span each way of a surface (at least 8); Alias' scale is not known")
    S.surfcore_transformer_max_samples = IntProperty(
        name="Maximum Number of Samples", default=MAX_SAMPLES, min=4, max=5000, update=_sampling_changed,
        description="The most samples used on one modifier or constraint (the rest dropped evenly)")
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


def unregister():
    if _draw["handler"] is not None:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(_draw["handler"], 'WINDOW')
        except ValueError:
            pass
        _draw["handler"] = None
    bpy.types.VIEW3D_MT_object_context_menu.remove(_context_menu)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
    for p in SCENE_PROPS:
        if hasattr(bpy.types.Scene, p):
            delattr(bpy.types.Scene, p)
