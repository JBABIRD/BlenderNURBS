# SPDX-License-Identifier: GPL-3.0-or-later
"""Object Edit > Feature Modifier (Alias 2024 and later): deformed copies of source objects (curves and surfaces), placed
from a source reference surface onto target reference surfaces.

From Alias 2027's help page (Tool Palette Reference > Object Edit > Feature Modifier) and its pictures; NOT compared with
Alias (no recording of its results). The plain geometric meaning used here:
  * every point of the feature is written as (u, v) on the source reference, normalized to 0..1, plus its distance from it
    along the Vector Options direction (Normal: the surface normal; X / Y / Z: that axis); points beyond the reference's
    edge carry on along its tangents;
  * Mirror (s -> 1 - s), Rotation (quarter turns about the middle of the range), then the feature's box in (s, t) is scaled
    by Keep Ratio and Scale in U / V about its middle (at most the whole range; past an edge it slides back in, as the
    help's pictures show), then Slide in U / V moves it: -1 to the low edge, +1 to the high edge;
  * the point is put at (s, t) on the target with the same distance along the target's normal (Flip Side: the other side).
  * CV Mode moves the CVs themselves; otherwise the source is sampled, the samples placed and the original structure
    (its degree, knots and spans) fitted to them by least squares, the edges fitted first so that surfaces sharing an edge
    keep sharing it. Min. Degree raises lower degrees first (exact).
The trims of a source surface keep their (u, v). Not built: Keep Continuity (G1 / G2), Shrink to Trim, curve references,
Multiple Outputs off (targets as one quilt), several tangent source references, Vector Options View / Picked.
"""
import json

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty

from .curveedit import basis_matrix

VECTORS = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}
SAMPLES = 8                 # samples per span in the fit (CV Mode off)


def _sc():
    from . import sc
    return sc


class Ref:
    """A reference surface: its range, size along u and v and the steps between points and (u, v)."""

    def __init__(self, S):
        self.S = S
        du, dv, ku, kv = S[0], S[1], S[2], S[3]
        self.u0, self.u1 = float(ku[du]), float(ku[len(ku) - du - 1])
        self.v0, self.v1 = float(kv[dv]), float(kv[len(kv) - dv - 1])
        if self.u1 <= self.u0 or self.v1 <= self.v0:
            raise ValueError("a reference surface has no area")
        ts = np.linspace(0.0, 1.0, 33)
        mid = lambda a, b: a + 0.5 * (b - a)
        pu = np.array(_sc().surface_eval(S, [(self.u(t), mid(self.v0, self.v1)) for t in ts])[0])
        pv = np.array(_sc().surface_eval(S, [(mid(self.u0, self.u1), self.v(t)) for t in ts])[0])
        self.len_u = float(np.linalg.norm(np.diff(pu, axis=0), axis=1).sum())
        self.len_v = float(np.linalg.norm(np.diff(pv, axis=0), axis=1).sum())

    def u(self, s):
        return self.u0 + s * (self.u1 - self.u0)

    def v(self, t):
        return self.v0 + t * (self.v1 - self.v0)

    def frame(self, u, v):
        d = _sc().surface_derivs(self.S, float(u), float(v), 1)
        P, Su, Sv = (np.array(x, dtype=np.float64) for x in (d[0][0], d[1][0], d[0][1]))
        n = np.cross(Su, Sv)
        ln = np.linalg.norm(n)
        return P, Su, Sv, (n / ln if ln > 0 else n)

    def clamp(self, u, v):
        return min(max(u, self.u0), self.u1), min(max(v, self.v0), self.v1)

    def read(self, pts, vec):
        """Points -> (s, t, distance): (u, v) on the surface normalized to 0..1 and the distance along the normal (vec
        None) or along vec; beyond the edges (u, v) carries on along the tangents."""
        sc = _sc()
        out = []
        V = None if vec is None else np.asarray(vec, dtype=np.float64)
        near = sc.face_closest_many(self.S, [], [tuple(map(float, p)) for p in pts])
        for p, (u, v, *_r) in zip(pts, near):
            p = np.asarray(p, dtype=np.float64)
            if V is not None:                   # along the vector: S(u, v) + c V = p (Newton from the closest point)
                c = 0.0
                for _i in range(30):
                    P, Su, Sv, _n = self.frame(u, v)
                    F = P + c * V - p
                    try:
                        d = np.linalg.solve(np.column_stack([Su, Sv, V]), -F)
                    except np.linalg.LinAlgError:
                        break
                    u, v = self.clamp(u + d[0], v + d[1])
                    c += d[2]
                    if abs(d[0]) + abs(d[1]) < 1e-12 * (self.u1 - self.u0 + self.v1 - self.v0):
                        break
            P, Su, Sv, n = self.frame(u, v)
            D = n if V is None else V
            try:
                a, b, c = np.linalg.solve(np.column_stack([Su, Sv, D]), p - P)
            except np.linalg.LinAlgError:
                a, b, c = 0.0, 0.0, float(np.dot(p - P, D))
            out.append(((u + a - self.u0) / (self.u1 - self.u0), (v + b - self.v0) / (self.v1 - self.v0), float(c)))
        return out

    def place(self, stc, vec, flip):
        """(s, t, distance) -> points on this surface (the inverse of read)."""
        sc = _sc()
        V = None if vec is None else np.asarray(vec, dtype=np.float64)
        sign = -1.0 if flip else 1.0
        uv = [(self.u(s), self.v(t)) for s, t, _c in stc]
        inside = [self.clamp(u, v) for u, v in uv]
        P, N = sc.surface_eval(self.S, inside)
        out = []
        for (u, v), (uc, vc), p, n, (_s, _t, c) in zip(uv, inside, P, N, stc):
            if (u, v) != (uc, vc):              # beyond the edge: along the tangents
                p, Su, Sv, n = self.frame(uc, vc)
                p = p + (u - uc) * Su + (v - vc) * Sv
            D = np.asarray(n, dtype=np.float64) if V is None else V
            out.append(np.asarray(p, dtype=np.float64) + sign * c * D)
        return out


def _turn(s, t, quarter):
    for _i in range(quarter % 4):               # +90 degrees: counterclockwise in (s, t)
        s, t = 1.0 - t, s
    return s, t


def placement(boxes, src, tgt, opts):
    """The map (s, t) -> (s', t') of Mirror, Rotation, Keep Ratio, Scale and Slide; boxes: (s, t) of the whole feature
    after Mirror and Rotation."""
    q = int(opts.get("rotation", 0)) // 90
    st = np.asarray(boxes, dtype=np.float64)
    lo, hi = st.min(axis=0), st.max(axis=0)
    size = hi - lo
    ls = (src.len_v, src.len_u) if q % 2 else (src.len_u, src.len_v)     # the source's lengths along the turned s, t
    f = np.array([tgt.len_u / max(ls[0], 1e-300), tgt.len_v / max(ls[1], 1e-300)])
    k = np.ones(2)
    if opts.get("keep_ratio"):
        k = f.min() / f
    scale = np.array([opts.get("scale_u", 1.0), opts.get("scale_v", 1.0)]) * k
    new = np.minimum(size * scale, 1.0)         # at most the whole target
    mid = 0.5 * (lo + hi)
    nlo = np.clip(mid - 0.5 * new, 0.0, 1.0 - new)      # past an edge: slid back in
    nhi = nlo + new
    slide = np.array([opts.get("slide_u", 0.0), opts.get("slide_v", 0.0)])
    nlo = nlo + np.where(slide < 0, slide * nlo, slide * (1.0 - nhi))
    ratio = np.where(size > 1e-12, new / np.maximum(size, 1e-12), scale)

    def go(s, t):
        p = (np.array([s, t]) - lo) * ratio + nlo
        return float(p[0]), float(p[1])
    return go


def _pre(s, t, opts):
    if opts.get("mirror"):
        s = 1.0 - s
    return _turn(s, t, int(opts.get("rotation", 0)) // 90)


# ---------------------------------------------------------------------------- the sources' structure and samples

def _raise(kind, g, min_degree):
    sc = _sc()
    if kind == "C":
        return sc.curve_change_degree(g, min_degree)[0] if g[0] < min_degree else g
    for d, i in (("u", 0), ("v", 1)):
        if g[i] < min_degree:
            g = sc.surface_change_degree(g, d, min_degree)[0]
    return g


def _params(k, deg, n):
    """Sample parameters: SAMPLES per span, at least the CV count."""
    br = np.unique(np.asarray(k[deg:len(k) - deg], dtype=np.float64))
    m = max(SAMPLES, -(-2 * n // max(len(br) - 1, 1)))
    return np.unique(np.concatenate([np.linspace(a, b, m + 1) for a, b in zip(br, br[1:])]))


def _clamped(deg, k):
    return len(set(k[:deg + 1])) == 1 and len(set(k[-deg - 1:])) == 1


def _fittable(kind, g):
    w = g[3] if kind == "C" else g[7]
    if w is not None and np.ptp(np.asarray(w, dtype=np.float64)) > 1e-12:
        return False
    return _clamped(g[0], g[1]) if kind == "C" else (_clamped(g[0], g[2]) and _clamped(g[1], g[3]))


def _held(B, X):
    """Least squares B C = X with the first and last C held at X's ends (B's first / last rows are those CVs)."""
    C = np.zeros((B.shape[1], X.shape[1]))
    C[0], C[-1] = X[0], X[-1]
    if B.shape[1] > 2:
        R = X - np.outer(B[:, 0], C[0]) - np.outer(B[:, -1], C[-1])
        C[1:-1] = np.linalg.lstsq(B[:, 1:-1], R, rcond=None)[0]
    return C


def _samples(kind, g):
    """(the sample points, how to fit placed points back into the structure)."""
    if kind == "C":
        deg, k, P, _w = g
        ts = _params(k, deg, len(P))
        B = basis_matrix(k, deg, ts)
        X = B @ np.asarray(P, dtype=np.float64)
        return X, lambda Y: (deg, list(k), [tuple(p) for p in _held(B, Y)], None)
    du, dv, ku, kv, nu, nv, P, _w = g
    us, vs = _params(ku, du, nu), _params(kv, dv, nv)
    Bu, Bv = basis_matrix(ku, du, us), basis_matrix(kv, dv, vs)
    C = np.asarray(P, dtype=np.float64).reshape(nu, nv, 3)
    X = np.einsum("ai,ijc,bj->abc", Bu, C, Bv)

    def fit(Y):
        Y = Y.reshape(len(us), len(vs), 3)
        D = np.zeros((nu, nv, 3))
        D[0], D[-1] = _held(Bv, Y[0]), _held(Bv, Y[-1])            # the edges first (shared edges stay shared)
        D[:, 0], D[:, -1] = _held(Bu, Y[:, 0]), _held(Bu, Y[:, -1])
        if nu > 2 and nv > 2:
            R = Y - np.einsum("ai,ijc,bj->abc", Bu, D, Bv)
            pu, pv = np.linalg.pinv(Bu[:, 1:-1]), np.linalg.pinv(Bv[:, 1:-1])
            D[1:-1, 1:-1] = np.einsum("ia,abc,jb->ijc", pu, R, pv)
        return (du, dv, list(ku), list(kv), nu, nv, [tuple(p) for p in D.reshape(-1, 3)], None)
    return X.reshape(-1, 3), fit


def feature_modify(src_S, tgt_S, sources, opts):
    """The placed copies of sources [(kind "C" / "S", world tuple)] from the source reference onto the target: a list of
    (kind, tuple, note)."""
    src, tgt = Ref(src_S), Ref(tgt_S)
    vec = VECTORS.get(opts.get("vector", "NORMAL"))
    md = int(opts.get("min_degree", 3))
    cv_mode = bool(opts.get("cv_mode", False))
    work = []
    for kind, g in sources:
        g = _raise(kind, g, md)
        notes = ""
        fit = None
        if not cv_mode:
            if _fittable(kind, g):
                pts, fit = _samples(kind, g)
            else:
                notes = "rational or unclamped: CV Mode used"
        if fit is None:
            pts = np.asarray(g[2] if kind == "C" else g[6], dtype=np.float64)
        stc = [(*_pre(s, t, opts), c) for s, t, c in src.read(pts, vec)]
        work.append((kind, g, fit, stc, notes))
    go = placement([x[:2] for w in work for x in w[3]], src, tgt, opts)
    out = []
    for kind, g, fit, stc, notes in work:
        placed = np.array(tgt.place([(*go(s, t), c) for s, t, c in stc], vec, opts.get("flip_side", False)))
        if fit is not None:
            out.append((kind, fit(placed), notes))
        elif kind == "C":
            out.append((kind, (g[0], list(g[1]), [tuple(p) for p in placed], g[3]), notes))
        else:
            out.append((kind, (*g[:6], [tuple(p) for p in placed], g[7]), notes))
    return out


# ---------------------------------------------------------------------------- history

OPT_KEYS = ("keep_ratio", "cv_mode", "min_degree", "scale_u", "scale_v", "slide_u", "slide_v", "mirror", "rotation",
            "flip_side", "vector")


def compute(spec, own):
    """The copy of spec["own"] (history): the whole feature placed again (its box depends on all of it)."""
    from .surftools import curve_world, surface_world
    ref, tgt = surface_world(spec["reference"]), surface_world(spec["target"])
    srcs = []
    for n in spec["feature"]:
        o = bpy.data.objects.get(n)
        if o is None:
            raise ValueError(f"the source object {n} is missing")
        srcs.append(("C", curve_world(o)) if "sc_curve" in o else ("S", surface_world(n)))
    res = feature_modify(ref, tgt, srcs, spec)
    return res[spec["feature"].index(own)]


def update_curve(ob, spec):
    from .curveedit import replace_curve
    replace_curve(ob, compute(spec, spec["own"])[1])


# ---------------------------------------------------------------------------- the operator

class SURFCORE_OT_feature_modifier(bpy.types.Operator):
    """Feature Modifier: takes a source object, either curves or surfaces, and makes one or more deformed copies based on
    the difference in shape and CV distribution between a source surface and a target surface(s)"""
    bl_idname = "surfcore.feature_modifier"
    bl_label = "Feature Modifier"
    bl_options = {'REGISTER', 'UNDO'}

    feature: StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})
    source_reference: StringProperty(name="Source Reference", default="", options={'HIDDEN', 'SKIP_SAVE'})
    targets: StringProperty(name="Target References", default="", options={'HIDDEN', 'SKIP_SAVE'})
    keep_ratio: BoolProperty(name="Keep Ratio", default=False,
                             description="Maintains the original proportions of the source geometry (off: the source "
                                         "objects are deformed to match the target)")
    multiple_outputs: BoolProperty(name="Multiple Outputs", default=True,
                                   description="The source object is applied to each separate surface selected for the "
                                               "Target Reference (off, the targets as one surface quilt: not built)")
    cv_mode: BoolProperty(name="CV Mode", default=False,
                          description="The structure of the original surface is used as input; each CV is moved (off: "
                                      "the structure fitted to the placed geometry)")
    min_degree: IntProperty(name="Min. Degree", default=3, min=1, max=9,
                            description="Lower degrees are raised to it (adds CVs)")
    lock_scale: BoolProperty(name="Lock Scale Controls", default=False,
                             description="Scale in V keeps the value of Scale in U")
    scale_u: FloatProperty(name="Scale in U", default=1.0, min=0.001, soft_max=3.0, precision=4,
                           description="Scales the output geometry (1: unchanged); not larger than the target")
    scale_v: FloatProperty(name="Scale in V", default=1.0, min=0.001, soft_max=3.0, precision=4,
                           description="Scales the output geometry (1: unchanged); not larger than the target")
    lock_slide: BoolProperty(name="Lock Slide Controls", default=False,
                             description="Slide in V keeps the value of Slide in U")
    slide_u: FloatProperty(name="Slide in U", default=0.0, min=-1.0, max=1.0, precision=4,
                           description="Moves the output geometry on the target surface (-1 to +1, 0: unchanged)")
    slide_v: FloatProperty(name="Slide in V", default=0.0, min=-1.0, max=1.0, precision=4,
                           description="Moves the output geometry on the target surface (-1 to +1, 0: unchanged)")
    mirror: BoolProperty(name="Mirror", default=False,
                         description="Mirror the source reference geometry, which changes the direction of the "
                                     "geometry on the target")
    rotation: EnumProperty(name="Rotation", default="0", items=[
        ("0", "0", "Unturned"), ("90", "+90 deg", "Turned by +90 degrees"), ("180", "180 deg", "Turned by 180 degrees"),
        ("270", "-90 deg", "Turned by -90 degrees")])
    flip_side: BoolProperty(name="Flip Side", default=False,
                            description="Places the geometry on the opposite normal direction")
    vector: EnumProperty(name="Vector Options", default="NORMAL", items=[
        ("X", "X", ""), ("Y", "Y", ""), ("Z", "Z", ""), ("NORMAL", "Normal", "The surfaces' normals (Alias default)")])
    history: BoolProperty(name="Create History", default=True,
                          description="The copies follow when the sources or the references change (Alias default)")

    def sc_then_pick(self, context):
        if self.source_reference and self.targets:
            return None
        return "pick the source reference (a surface), then Space"

    def sc_second_take(self, context, obs):
        from . import is_surface
        from .prompts import set_status
        surfs = [o for o in obs if is_surface(o)]
        if not self.source_reference:
            if len(surfs) != 1:
                return False
            if not self.feature:
                self.feature = json.dumps(sorted(self._sc_first))
            self.source_reference = surfs[0].name
            self._sc_first = set(self._sc_first) | {surfs[0].name}
            self._sc_then = "pick the target references (surfaces), then Space"
            set_status(context, f"{self.bl_label}: {self._sc_then}.   Esc: cancel")
            return False
        if not surfs:
            return False
        self.targets = json.dumps([o.name for o in surfs])
        return True

    def draw(self, context):
        L = self.layout
        L.label(text="Options")
        L.prop(self, "keep_ratio")
        L.prop(self, "multiple_outputs")
        L.prop(self, "cv_mode")
        L.prop(self, "min_degree")
        L.label(text="Transform Options")
        L.prop(self, "lock_scale")
        L.prop(self, "scale_u")
        row = L.row()
        row.enabled = not self.lock_scale
        row.prop(self, "scale_v")
        L.prop(self, "lock_slide")
        L.prop(self, "slide_u")
        row = L.row()
        row.enabled = not self.lock_slide
        row.prop(self, "slide_v")
        L.prop(self, "mirror")
        L.prop(self, "rotation")
        L.prop(self, "flip_side")
        L.prop(self, "vector")
        L.prop(self, "history")

    def opts(self):
        o = {k: getattr(self, k) for k in OPT_KEYS}
        o["rotation"] = int(self.rotation)
        if self.lock_scale:
            o["scale_v"] = self.scale_u
        if self.lock_slide:
            o["slide_v"] = self.slide_u
        return o

    def execute(self, context):
        from . import is_surface
        from .curves import is_sc_curve
        from .curveedit import new_curve
        from .importing import TRIM_KEY
        from .prompts import _picked_inputs
        from .surfedit import _select
        from .surftools import BUILD_KEY, curve_world, make_or_update, surface_world
        context.view_layer.update()
        ref = bpy.data.objects.get(self.source_reference)
        tgts = [bpy.data.objects.get(n) for n in json.loads(self.targets or "[]")]
        tgts = [o for o in tgts if o is not None and is_surface(o)]
        if ref is None or not is_surface(ref) or not tgts:
            self.report({'INFO'}, "Feature Modifier: pick the source objects, Space, the source reference, Space, the "
                                  "target references, Space")
            return {'CANCELLED'}
        if TRIM_KEY in ref:
            self.report({'WARNING'}, "Feature Modifier: Trimmed surfaces cannot be used as a reference source.")
            return {'CANCELLED'}
        if len(tgts) > 1 and not self.multiple_outputs:
            self.report({'WARNING'}, "Feature Modifier: Multiple Outputs off (the targets as one quilt) is not built")
            return {'CANCELLED'}
        skip = {ref.name} | {o.name for o in tgts}
        names = json.loads(self.feature or "[]") or [o.name for o in _picked_inputs(context)]
        feature = [bpy.data.objects[n] for n in names if n in bpy.data.objects and n not in skip]
        feature = [o for o in feature if is_surface(o) or is_sc_curve(o)]
        if not feature:
            self.report({'INFO'}, "Feature Modifier: pick the source objects (curves or surfaces) first")
            return {'CANCELLED'}
        self.feature = json.dumps([o.name for o in feature])
        srcs = [("S", surface_world(o.name)) if is_surface(o) else ("C", curve_world(o)) for o in feature]
        opts = self.opts()
        made, notes = [], []
        for t in tgts:
            base = {"reference": ref.name, "target": t.name, "feature": [o.name for o in feature],
                    "surfaces": [ref.name, t.name] + [o.name for o in feature if is_surface(o)],
                    "curves": [o.name for o in feature if not is_surface(o)], **opts}
            try:
                res = feature_modify(surface_world(ref.name), surface_world(t.name), srcs, opts)
            except (ValueError, np.linalg.LinAlgError) as e:
                self.report({'WARNING'}, f"Feature Modifier: {t.name}: {e}")
                continue
            for o, (kind, g, note) in zip(feature, res):
                if note:
                    notes.append(f"{o.name}: {note}")
                if kind == "C":
                    ob = new_curve(context, o.name + "_feature", g, o)
                    if self.history:
                        ob[BUILD_KEY] = json.dumps(dict(base, tool="FEATUREMOD_CURVE", own=o.name))
                else:
                    ob = make_or_update(None, dict(base, tool="FEATUREMOD", own=o.name), o.name + "_feature",
                                        o.users_collection)
                    if not self.history:
                        del ob[BUILD_KEY]
                made.append(ob)
        if made:
            _select(context, made)
        self.report({'INFO'}, f"Feature Modifier: {len(made)} object(s) on {len(tgts)} target(s)"
                    + ("; " + "; ".join(sorted(set(notes))) if notes else ""))
        return {'FINISHED'} if made else {'CANCELLED'}


CLASSES = (SURFCORE_OT_feature_modifier,)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
