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

Not built: the region of interest Alias estimates from the constraints (parts outside are clamped), Scale Tangent (the help
says only "a value of zero gives tangent continuity"), Fitting Objective / Effort (the help: "optimizes fitting for hull
shape / for accuracy", "the larger the number, the tighter the gap": no rule or values), Stress, the sample and clamp
drawing, Show Pick Mask, meshes as targets, and the right-click menus (the rigid mode and continuity are
options of Add Rigid Targets / Add Constraints).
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


# --------------------------------------------------------------------------- the warp

def _dedupe(X, D, eps):
    """Value samples closer than eps to an earlier one dropped (the first wins: constraints come first)."""
    keep = []
    for i, x in enumerate(X):
        if not keep or np.min(np.linalg.norm(X[keep] - x, axis=1)) > eps:
            keep.append(i)
    return X[keep], D[keep]


def solve_warp(C, D, G, eps=1e-9):
    """The smoothest displacement field (r^3 kernel, affine part) with value D at the points C and no change of slope at the
    points G (Hermite conditions). Returns the field as a function of an (n, 3) array."""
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


def rig_field(d, density=None, most=None):
    """The rig's displacement field now: (field, number of samples), or (None, 0) without modifiers. density, most: Sampling
    Density and Maximum Number of Samples (None: the scene's settings)."""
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
    for kind, T in list(d["flexible"].values()) + [v[:2] for v in d["rigid"].values()]:
        every.append(np.array(T[6] if kind == "S" else T[2], dtype=float))
    box = box_corners(np.vstack(every))
    C, D = np.vstack(vals_c + [box]), np.vstack(vals_d + [np.zeros((8, 3))])
    G = np.vstack(slopes + [box])
    size = float(np.linalg.norm(box.max(axis=0) - box.min(axis=0))) or 1.0
    return solve_warp(C, D, G, eps=1e-7 * size), len(C) + len(G)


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
    flex = [(bpy.data.objects.get(n), (k, _as(k, T))) for n, (k, T) in d["flexible"].items()]
    flex = [(o, b) for o, b in flex if o is not None]
    if field is None:
        for o, (kind, T) in flex:
            _write_tuple(o, kind, T)
    else:
        fn = lambda X: X + field(X)
        fit = (tuple(d["min_degree"]), tuple(d["min_spans"]))
        move_from([o for o, _b in flex], fn, [b for _o, b in flex], fit)
    for n, (kind, T, mode) in d["rigid"].items():
        o = bpy.data.objects.get(n)
        if o is None:
            continue
        T = _as(kind, T)
        P = np.array(T[6] if kind == "S" else T[2], dtype=float)
        _write_tuple(o, kind, T, P if field is None else rigid_motion(P, P + field(P), mode))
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
    """Transformer Rig (Alias: Object Edit): a rig on the picked surfaces and curves (flexible targets); add modifiers and
    constraints, then move the modifiers: the targets follow"""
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
        obs = _cv_targets(_picked(context))
        if not obs:
            self.report({'INFO'}, "Transformer Rig: pick the surfaces and curves to change (flexible targets)")
            return {'CANCELLED'}
        rig = bpy.data.objects.new("Transformer Rig", None)
        (context.collection or context.scene.collection).objects.link(rig)
        from .rigs import bbox
        lo, hi = bbox(obs)
        rig.location = (lo + hi) / 2
        rig.empty_display_type = 'CUBE'
        rig.empty_display_size = float(max((hi - lo).max() / 2, 1e-3))
        rig.hide_render = True
        d = {"flexible": {o.name: _tuple(o) for o in obs}, "rigid": {}, "free": {}, "predefined": [], "constraints": {},
             "clampers": {}, "min_degree": [self.min_degree_u, self.min_degree_v],
             "min_spans": [self.min_spans_u, self.min_spans_v]}
        _save(rig, d)
        self.report({'INFO'}, f"Transformer Rig: {len(obs)} flexible target(s); add modifiers (Add Free Modifiers)")
        return {'FINISHED'}


class SURFCORE_OT_transformer_rig_flexible(_Tool, bpy.types.Operator):
    """Add Flexible Targets (Alias): surfaces and curves whose shape the rig changes"""
    bl_idname = "surfcore.transformer_rig_flexible"
    bl_label = "Add Flexible Targets"

    def execute(self, context):
        rig = self._rig(context)
        if rig is None:
            return {'CANCELLED'}
        d = data(rig)
        obs = [o for o in _cv_targets(_picked(context)) if o.name not in parts(d) or o.name in d["rigid"]]
        if not obs:
            self.report({'INFO'}, "Add Flexible Targets: pick surfaces or curves not yet in the rig")
            return {'CANCELLED'}
        for o in obs:
            if o.name in d["rigid"]:                       # Alias' menu switches a target between rigid and flexible
                kind, T, _mode = d["rigid"].pop(o.name)
                d["flexible"][o.name] = [kind, T]
            else:
                d["flexible"][o.name] = _tuple(o)
        return self._done(context, rig, d, f"{len(obs)} flexible target(s) added")


class SURFCORE_OT_transformer_rig_rigid(_Tool, bpy.types.Operator):
    """Add Rigid Targets (Alias): surfaces and curves that move with the modification but keep their shape"""
    bl_idname = "surfcore.transformer_rig_rigid"
    bl_label = "Add Rigid Targets"
    mode: EnumProperty(name="Rigid", items=RIGID_MODES, default="RIGID",
                       description="Alias' rigid target menu: Rigid, Rigid Translate, or translation along one world axis")

    def execute(self, context):
        rig = self._rig(context)
        if rig is None:
            return {'CANCELLED'}
        d = data(rig)
        obs = [o for o in _cv_targets(_picked(context)) if o.name not in parts(d) or o.name in d["flexible"] or o.name in d["rigid"]]
        if not obs:
            self.report({'INFO'}, "Add Rigid Targets: pick surfaces or curves")
            return {'CANCELLED'}
        for o in obs:
            if o.name in d["flexible"]:
                kind, T = d["flexible"].pop(o.name)
            elif o.name in d["rigid"]:
                kind, T = d["rigid"][o.name][:2]
            else:
                kind, T = _tuple(o)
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
        from .latticerig import _write_tuple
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
                    _write_tuple(o, base[0], _as(base[0], base[1]))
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
        from .latticerig import _write_tuple
        rig = self._rig(context)
        if rig is None:
            return {'CANCELLED'}
        d = data(rig)
        _end(context, rig)
        for n, v in list(d["flexible"].items()) + list(d["rigid"].items()):
            o = bpy.data.objects.get(n)
            if o is not None and not _unshrink(d, n, o):
                _write_tuple(o, v[0], _as(v[0], v[1]))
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
               "surfcore_transformer_trim_shrink")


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
        hit = _lines[rig.name] = (raw, polylines([whole.get(n, v) for n, v in d["flexible"].items()] + [v[:2] for v in d["rigid"].values()]))
    return hit[1]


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
    gpu.state.blend_set('NONE')


def _redraw(context):
    for area in context.window.screen.areas if context.window else ():
        if area.type == 'VIEW_3D':
            area.tag_redraw()


def _shown_changed(scene, context):
    hide_changed(scene)
    _redraw(context)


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


CLASSES = (SURFCORE_OT_transformer_rig, SURFCORE_OT_transformer_rig_flexible, SURFCORE_OT_transformer_rig_rigid,
           SURFCORE_OT_transformer_rig_free_modifier, SURFCORE_OT_transformer_rig_predefined_modifier,
           SURFCORE_OT_transformer_rig_constraint, SURFCORE_OT_transformer_rig_clamper, SURFCORE_OT_transformer_rig_remove,
           SURFCORE_OT_transformer_rig_go, SURFCORE_OT_transformer_rig_revert, SURFCORE_OT_transformer_rig_commit)


def register():
    from .prompts import PICKS, prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c) if c.bl_idname in PICKS else c)
    _scene_props()
    if _draw["handler"] is None:
        _draw["handler"] = bpy.types.SpaceView3D.draw_handler_add(_draw_view, (), 'WINDOW', 'POST_VIEW')


def unregister():
    if _draw["handler"] is not None:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(_draw["handler"], 'WINDOW')
        except ValueError:
            pass
        _draw["handler"] = None
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
    for p in SCENE_PROPS:
        if hasattr(bpy.types.Scene, p):
            delattr(bpy.types.Scene, p)
