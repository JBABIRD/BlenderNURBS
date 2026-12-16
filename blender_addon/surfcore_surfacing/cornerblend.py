# SPDX-License-Identifier: GPL-3.0-or-later
"""Corner Blend as Alias 2027.1 builds it (Surfaces palette; alias_check/CORNER_BLEND_2027.md).

Input: three blend surfaces that run into each other in a corner (fillets, trimmed or not) and the base surface
two of them run along. The result is one four-sided surface, tangent (G1) or curvature continuous (G2) to all
four, with its 4th edge on the base; the blends are trimmed at its edges. It shares Ball Corner's construction
(ballcorner.ball_corner) with Corner Blend's own edge curves, all measured in Alias:

- the 4th edge starts 7/15 of the reference length (the third blend's radius when the tops are level) from the
  corner of the two contact lines; Alias shows that point as Side A / Side B Param;
- sides: a cubic in the plane of the top edge's end, its foot on the base and the point on the base, its CVs
  SIDE_HELPER of the way to the foot (a circle's 0.5523), projected onto the blend (four curves, within 0.0005 x the
  radius of Alias');
- top edge with the tops at different heights: unrolled cubic, flat ends, arms TOP_ARMS (within 0.02 mm);
- 4th edge Freeform: cubic along the contact lines, arms setback / (1.017 + 0.684 x Form Factor) (four values);
  Fillet: an arc of the Base Radius at Form Factor 1, arms setback / (1.309 + 0.502 x Form Factor) (two values).
"""

import json

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty

SIDE_HELPER = (4.0 / 3.0 * (2.0 ** 0.5 - 1.0),)
TOP_ARMS = (0.3657, 0.3657)
SETBACK = 7.0 / 15.0
SKEW = 0.0785                       # arms with unequal setbacks: the shorter side's grows, the longer's shrinks
# cross tangents along the edges as fractions from one end to the other (degree 5 CVs of Alias' result)
ALONG_SIDE = (0.0, 0.0, 0.157, 0.375, 0.656, 1.0)
ALONG_BASE = (0.0, 0.356, 0.709, 0.953, 1.0, 1.0)


def base_arms(form_factor=1.0, fillet=False):
    """The 4th edge's arms as fractions of the two setbacks."""
    k = 1.0 / (1.309 + 0.502 * form_factor) if fillet else 1.0 / (1.017 + 0.684 * form_factor)

    def arms(a, b):
        r = (b / a) ** SKEW if a > 1e-12 and b > 1e-12 else 1.0
        return min(0.98, k * r), min(0.98, k / r)
    return arms


def start_net(P, ta, tb):
    """Alias' inner CVs for a 6 x 6 net whose boundary is set (P[i, j]: i from the top edge to the base, j from
    the first blend's side to the second's). ta, tb: the contact lines' directions on the base."""
    P = P.copy()
    for j0, j1 in ((0, 1), (5, 4)):                         # beside the sides: along the blends
        t, b = P[0, j1] - P[0, j0], P[5, j1] - P[5, j0]
        for i in range(1, 5):
            P[i, j1] = P[i, j0] + t + (b - t) * ALONG_SIDE[i]
    ca, cb = P[1, 0] - P[0, 0], P[1, 5] - P[0, 5]           # below the top edge: down the third blend
    va, vb = P[4, 0] - P[5, 0], P[4, 5] - P[5, 5]           # above the base: each vector split along the two lines
    M = np.stack([ta, tb], 1)
    qa, qb = np.linalg.lstsq(M, va, rcond=None)[0], np.linalg.lstsq(M, vb, rcond=None)[0]
    ra, rb = va - M @ qa, vb - M @ qb
    for j in range(1, 5):
        P[1, j] = P[0, j] + ca + (cb - ca) * j / 5.0
        g, h = ALONG_BASE[j], 1.0 - ALONG_BASE[5 - j]
        P[4, j] = (P[5, j] + ta * (qa[0] + (qb[0] - qa[0]) * g) + tb * (qa[1] + (qb[1] - qa[1]) * h)
                   + ra + (rb - ra) * j / 5.0)
    for j, j1 in ((2, 1), (3, 4)):                          # the four inner ones, from the corner next to each
        P[2, j] = P[2, j1] + 0.92 * (P[1, j] - P[1, j1])
        P[3, j] = P[3, j1] + 1.25 * (P[4, j] - P[4, j1])
    return P


def _rules(form_factor=1.0, fillet=False):
    return {"side": SIDE_HELPER, "top": TOP_ARMS, "base": base_arms(form_factor, fillet), "start": start_net}


def _contacts(sc, T, P):
    """The two blends along the base (pick order) as ballcorner._Side, and the corner K of their contact lines."""
    from .ballcorner import _Side, _edge_cross, _size, contact_edge
    size = max(_size(sc, S) for S in list(T) + [P])
    edges = [contact_edge(sc, F, P, 1e-3 * size) for F in T]
    touch = [k for k in range(3) if edges[k]]
    if len(touch) != 2:
        raise ValueError("two of the three blend surfaces must run along the base surface, tangent to it (the third "
                         "one between the walls)")
    ia, ib = touch
    K, kd = _edge_cross(sc, T[ia], edges[ia], T[ib], edges[ib])
    if kd > 1e-2 * size:
        raise ValueError("the two blends' lines on the base surface do not meet in a corner")
    return _Side(sc, T[ia], edges[ia]), _Side(sc, T[ib], edges[ib]), K


def _param_distance(side, K, t):
    """Distance along the contact line from the corner K to the fraction t of the line."""
    lo, hi = side.al
    a, aK = lo + (hi - lo) * t, side.station(K)
    s, ts = side.along_table(aK, 1.0 if a >= aK else -1.0)
    return float(np.interp(abs(a - aK), np.abs(ts - aK), s))


def _param_at(side, K, d):
    """The fraction of the contact line at the distance d from K, away from the corner (the longer side)."""
    lo, hi = side.al
    aK = side.station(K)
    sgn = 1.0 if hi - aK >= aK - lo else -1.0
    s, ts = side.along_table(aK, sgn)
    return (float(np.interp(d, s, ts)) - lo) / (hi - lo)


def corner_blend(sc, T, P, spec):
    """The result of ballcorner.ball_corner with Corner Blend's rules and the options in spec, plus the Side A / B
    Params used ("params")."""
    from .ballcorner import _ref_length, _size, _top_ends, ball_corner
    sa, sb, K = _contacts(sc, T, P)
    F3 = next(F for F in T if F is not sa.F and F is not sb.F)
    tol = 1e-3 * max(_size(sc, S) for S in list(T) + [P])
    _e, A_a, A_b, _on = _top_ends(sc, F3, sa.F, sb.F, sa, sb, tol)
    L = _ref_length(sc, F3, A_a, A_b) or sa.radius(sa.station(A_a))
    fillet = spec.get("base_curve") == "FILLET"
    if fillet:                                              # an arc of the Base Radius tangent to both lines
        ta, tb = sa._contact(sa.station(K))[1], sb._contact(sb.station(K))[1]
        if ta @ (A_b - K) > 0:
            ta = -ta                                        # away from the corner along each line
        if tb @ (A_a - K) > 0:
            tb = -tb
        th = np.arccos(np.clip(ta @ tb, -1.0, 1.0))
        da = db = float(spec.get("base_radius", 0.0)) / np.tan(0.5 * th)
        if da <= 0:
            raise ValueError("Base Radius must be larger than 0")
    else:
        da = _param_distance(sa, K, spec["side_a"]) if spec.get("side_a") else SETBACK * L
        db = _param_distance(sb, K, spec["side_b"]) if spec.get("side_b") else SETBACK * L
    res = ball_corner(sc, T, P, da / L, db / L, tol_deg=spec.get("tol_deg", 0.1), max_spans=spec.get("max_spans", 10),
                      continuity=spec.get("continuity", "TANGENT"), explicit=spec.get("explicit"),
                      rules=_rules(spec.get("form_factor", 1.0), fillet))
    res["params"] = (_param_at(sa, K, da), _param_at(sb, K, db))
    return res


def compute_build(sc, surfs, spec):
    """History (surftools._compute, tool CORNERBLEND): (surface, note, None, contacts)."""
    from .ballcorner import _note
    names = spec["surfaces"]
    res = corner_blend(sc, surfs[:3], surfs[3], spec)
    ia, ib, i3 = res["order"]
    uva, uvb, uvp, uvt = res["cuts"]
    awa, awb, awp, awt = res["away"]
    contacts, away = {}, {}
    if spec.get("blend_trim", True):
        contacts.update({names[ia]: uva, names[ib]: uvb})
        away.update({names[ia]: awa, names[ib]: awb})
        if uvt:
            contacts[names[i3]], away[names[i3]] = uvt, awt
    if spec.get("base_trim", True):
        contacts[names[3]], away[names[3]] = uvp, awp
    if contacts:
        contacts["_away_uv"] = away
    note = (f"degree {res['surface'][0]} x {res['surface'][1]}, " + _note(res)
            + "; Side A {:.4f}, Side B {:.4f}".format(*res["params"]))
    return res["surface"], note, None, contacts or None


TRIM_TYPES = [("TRIM", "Trimmed Surface", "Trimmed at the blend's edges (Alias' default)"),
              ("COS", "Curves on Surface", "Curves on surface where the blend's edges lie, nothing trimmed"),
              ("OFF", "Off", "Left as it is")]


class SURFCORE_OT_corner_blend(bpy.types.Operator):
    """Corner Blend (Alias): one four-sided surface where three blend surfaces run into each other in a corner, its
    4th edge on the base surface, tangent or curvature continuous to all four; the blends are trimmed. Pick the
    three blend surfaces, then the base surface"""
    bl_idname = "surfcore.corner_blend"
    bl_label = "Corner Blend"
    bl_options = {'REGISTER', 'UNDO'}

    continuity: EnumProperty(name="Continuity Type", default="TANGENT", items=[
        ("TANGENT", "G1 Tangent", "Tangent to the three blends and the base surface (Alias' default)"),
        ("CURVATURE", "G2 Curvature", "Also the curvature across each edge matches the surface it meets")])
    tolerance: FloatProperty(name="Tangent Tolerance", default=0.1, min=0.01, max=5.0,
                             description="Spans are added until the surface is tangent within this many degrees (0.1 "
                                         "gives Alias' single span on three fillets of the same radius)")
    explicit_control: BoolProperty(name="Explicit Control", default=False,
                                   description="Set the degree and spans; no spans are then added for continuity "
                                               "(Alias: off)")
    u_degree: IntProperty(name="U Degree", default=5, min=3, max=9, description="Degree from side to side (Alias: 5)")
    v_degree: IntProperty(name="V Degree", default=5, min=3, max=9,
                          description="Degree from the top edge to the base (Alias: 5)")
    u_spans: IntProperty(name="U Spans", default=1, min=1, max=30, description="Spans from side to side (Alias: 1)")
    v_spans: IntProperty(name="V Spans", default=1, min=1, max=30,
                         description="Spans from the top edge to the base (Alias: 1)")
    base_curve: EnumProperty(name="Base Curve Type", default="FREEFORM", items=[
        ("FREEFORM", "Freeform", "The 4th edge runs between two points on the blends' lines on the base (Alias' "
                                 "default)"),
        ("FILLET", "Fillet", "The 4th edge is an arc of the Base Radius tangent to both lines")])
    base_radius: FloatProperty(name="Base Radius", default=0.01, min=0.0, unit='LENGTH', precision=4,
                               description="Radius of the 4th edge (Base Curve Type Fillet; Alias: 10 mm)")
    form_factor: FloatProperty(name="Form Factor", default=1.0, min=0.1, max=2.0,
                               description="How far the 4th edge reaches into the corner: smaller is sharper, larger "
                                           "flatter (Alias: 1)")
    side_a: FloatProperty(name="Side A Param", default=0.0, min=0.0, max=1.0, precision=4,
                          description="Where the 4th edge starts along the first blend's line on the base (0 to 1 from "
                                      "its start; 0: Alias' own position, shown in the status line)")
    side_b: FloatProperty(name="Side B Param", default=0.0, min=0.0, max=1.0, precision=4,
                          description="The same on the second blend")
    base_trim: EnumProperty(name="Base Trim Type", default="TRIM", items=TRIM_TYPES,
                            description="What happens to the base surface. A base that still runs on under the blends "
                                        "gets the 4th edge as a curve on surface (as in Alias)")
    blend_trim: EnumProperty(name="Blend Trim Type", default="TRIM", items=TRIM_TYPES,
                             description="What happens to the three blend surfaces")
    continuity_check: BoolProperty(name="Continuity Check", default=False,
                                   description="Continuity locators along the edges (Alias: off)")
    create_history: BoolProperty(name="Create History", default=True,
                                 description="The corner follows its four surfaces (Alias: on)")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "continuity")
        lay.prop(self, "explicit_control")
        if self.explicit_control:
            for p in ("u_degree", "v_degree", "u_spans", "v_spans"):
                lay.prop(self, p)
        else:
            lay.prop(self, "tolerance")
        lay.prop(self, "base_curve")
        if self.base_curve == "FILLET":
            lay.prop(self, "base_radius")
        lay.prop(self, "form_factor")
        if self.base_curve == "FREEFORM":
            lay.prop(self, "side_a")
            lay.prop(self, "side_b")
        for p in ("base_trim", "blend_trim", "continuity_check", "create_history"):
            lay.prop(self, p)

    def execute(self, context):
        from . import create_cage, rebuild_display, remember_selection, sc
        from .importing import _inside as inside
        from .surfedit import _make_cos, current_loops
        from .surftools import BUILD_KEY, _input_surfaces, record_retrim, retrim_inputs, surface_world
        context.view_layer.update()
        ss = _input_surfaces(context)
        if len(ss) != 4:
            self.report({'INFO'}, "Corner Blend: pick the three blend surfaces, then the base surface")
            return {'CANCELLED'}
        spec = {"tool": "CORNERBLEND", "curves": [], "surfaces": [o.name for o in ss], "continuity": self.continuity,
                "tol_deg": self.tolerance, "form_factor": self.form_factor, "base_curve": self.base_curve,
                "base_trim": self.base_trim != "OFF", "blend_trim": self.blend_trim != "OFF"}
        if self.base_curve == "FILLET":
            spec["base_radius"] = self.base_radius
        else:
            spec.update(side_a=self.side_a, side_b=self.side_b)
        if self.explicit_control:
            spec["explicit"] = [self.v_degree, self.u_degree, self.v_spans, self.u_spans]
        try:
            S, note, _loops, contacts = compute_build(sc, [surface_world(o.name) for o in ss], spec)
        except (ValueError, ZeroDivisionError, RuntimeError) as e:
            self.report({'WARNING'}, f"Corner Blend: {e}")
            return {'CANCELLED'}
        ob = create_cage("cornerblend", S, list(ss[3].users_collection))
        contacts = contacts or {}
        away = contacts.pop("_away_uv", {})
        base = ss[3].name
        trims = {n: uv for n, uv in contacts.items() if (self.base_trim if n == base else self.blend_trim) == "TRIM"}
        if base in trims:                               # the base runs on under the blends (they did not trim it):
            loops = current_loops(ss[3])                # the 4th edge closes no region; as Alias, a curve on surface
            if any(inside(tuple(contacts[base][e]), loops) for e in (0, -1)):
                del trims[base]
        cos = [n for n in contacts if n not in trims]
        spec["base_trim"], spec["blend_trim"] = base in trims, any(n != base for n in trims)
        ob[BUILD_KEY] = json.dumps(spec)
        ob["sc_report"] = note
        rebuild_display(ob)
        if trims:
            record_retrim(ob, [bpy.data.objects[n] for n in trims])
            retrim_inputs(ob, json.loads(ob[BUILD_KEY])["retrim"], {**trims, "_away_uv": away})
        for n in cos:
            uv = [tuple(map(float, q)) for q in contacts[n]]
            if n == base:
                uv = uv[1:-1]                               # without the trim's run-outs
            _make_cos(context, f"{ob.name}_{n}_cos", sc.surface_eval(surface_world(n), uv)[0], uv, bpy.data.objects[n])
        if not self.create_history:
            del ob[BUILD_KEY]
        if self.continuity_check:
            from .diagnose import continuity_locator
            summary = continuity_locator(context, [ob] + list(ss), "G2" if self.continuity == "CURVATURE" else "G1",
                                         only=ob.name)
            if summary:
                note += f"; continuity: {summary}"
        for o in context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        context.view_layer.objects.active = ob
        remember_selection(context.view_layer)
        self.report({'INFO'}, f"Corner Blend: {note}" + (f"; {len(cos)} curve(s) on surface" if cos else ""))
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_corner_blend,)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
