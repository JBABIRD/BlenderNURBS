# SPDX-License-Identifier: GPL-3.0-or-later
"""FDesign (Object Edit; Surfcore's own, Alias has no such tool): curves and surfaces that sit on or near a reference surface change the way
the reference was changed. Pick them, the reference and the modified reference (one of the same U, V and CV structure is the normal case).

    where a point goes    fdesignmath.Field: by its (u, v) on the reference and its distance from it; several pairs for a reference of
                          several patches; Rotation, Factor, Alignment, Fixed Edges
    what is built         every curve and surface within Tolerance of the exact shape: its degree raised as far as that needs, then its spans;
                          so surfaces that met still meet, along trim edges as well (fdesignmath.carry, which measures it afterwards)

The objects themselves are changed, without history (their old shape is gone, so nothing could be built again from it); with Duplicate copies
are made, which follow the originals and the references (history "FDESIGN" / "FDESIGN_CURVE"). The step in the view shows the exact shape as
lines; Done runs the operator's `execute`, which the options window runs again. Not the same as Feature Modifier (featuremod.py), Alias' tool."""
import copy
import json

import bpy
import numpy as np
from bpy.props import BoolProperty, FloatProperty, IntProperty, StringProperty

from . import fdesignmath as fm, handchange
from .meshselect import STEP, _layout_buttons
from .refmove import START, TARGET, _Move, _ray

SHOWN, FIXED = (1.0, 0.55, 0.15, 1.0), (1.0, 0.25, 0.25, 1.0)
EDGE_PX = 14.0
OPTIONS = ("rotation", "alignment", "factor", "tangent", "fade", "tolerance", "max_degree", "keep_structure")
# what would build a changed object again from its old inputs, or trim it again by its old curves
OLD_HISTORY = ("sc_build", "sc_tool", "sc_fillet_check", "sc_suspended", "sc_trim_history", "sc_trim_tool", "sc_align", "sc_blend", "sc_sblend",
               "sc_corner", "sc_refs", "sc_rig", *handchange.KEYS)


# --------------------------------------------------------------------------- objects

def _kind(ob):
    from . import is_surface
    from .curves import is_sc_curve
    return "S" if is_surface(ob) else "C" if ob is not None and is_sc_curve(ob) else None


def _world(ob):
    if _kind(ob) == "S":
        from .surfedit import sworld
        return sworld(ob)
    from .curveedit import world
    return world(ob)


def _loops(ob):
    from .importing import TRIM_KEY
    return json.loads(ob[TRIM_KEY])["loops"] if TRIM_KEY in ob else None


def geometry(obs):
    """The curves and surfaces among the picked objects, with what lies in picked groups; and how many others were picked."""
    out, others = {}, 0
    for ob in obs:
        family = [o for o in (ob, *ob.children_recursive) if _kind(o)]
        others += not family
        out.update((o.name, o) for o in family)
    return list(out.values()), others


def everything(context):
    """All curves and surfaces in sight that can be picked: no templates, no reference files, nothing on a Reference layer."""
    from .picking import matches
    return [o.name for o in context.visible_objects if _kind(o) and matches(o, "OBJECT")]


def _host(ob):
    """The surface a curve on surface lies on, by name."""
    try:
        return json.loads(ob["sc_cos"]).get("surface") if ob is not None and "sc_cos" in ob else None
    except ValueError:
        return None


def _turn(A, B):
    """How the modified reference's object is turned against the reference's; None when it is not (some degrees)."""
    turn = B.matrix_world.to_3x3().normalized() @ A.matrix_world.to_3x3().normalized().inverted()
    return None if turn.determinant() < 0 or turn.to_quaternion().angle % (2 * np.pi) < 0.1 else turn


def _turned_back(A, B, T):
    """The modified reference (its world tuple T) without the turn of its object against the reference's; None when there is none (some degrees)."""
    turn = _turn(A, B)
    if turn is None:
        return None
    return (*T[:6], [tuple(p) for p in (np.asarray(T[6], dtype=np.float64) @ np.array(turn, dtype=np.float64)).tolist()], T[7])


def field_of(spec):
    """(the field of a run, what Alignment and the patches have to say)"""
    pairs, said = [], []
    for a, b in spec["pairs"]:
        A, B = bpy.data.objects.get(a), bpy.data.objects.get(b)
        for n, o in ((a, A), (b, B)):
            if o is None:
                raise ValueError(f"the reference {n} is missing")
            if _kind(o) != "S":
                raise ValueError(f"{n} is no surface: a reference must be one")
        S, T = _world(A), _world(B)
        T1, how, doubt = fm.aligned(S, T, _turned_back(A, B, T))
        if how and spec["alignment"]:
            T = T1
            said.append(f"{b}: {how}" + (" (turned or mirrored instead? then switch Alignment off)" if doubt else ""))
        elif how:
            said.append(f"{b} runs another way than {a} ({how})" + (" or was turned or mirrored: Alignment on in the first case, off in the second" if doubt
                                                                     else "; Alignment would set it right"))
        pairs.append((S, T))
    if not pairs:
        raise ValueError("click the reference and the modified reference")
    fixed = []
    for n, e in spec.get("edges") or ():
        o = bpy.data.objects.get(n)
        if o is not None and _kind(o) == "S" and n in spec["feature"]:
            fixed.append(fm.patch_edge(_world(o), e))
    seams = _open_seams(pairs)
    field = fm.Field(pairs, spec["rotation"], spec["factor"], fm.Fixed(fixed, spec["tangent"], spec["fade"]) if fixed else None)
    field.kinked = any("at an angle" in s for s in seams)
    return field, said + seams


def _open_seams(pairs):
    """Reference patches that meet while their modified ones do not: what crosses that seam would tear. And those that meet at an angle, before
    or afterwards: what crosses that edge gets a kink, which no single surface can follow."""
    from .units import mm_per_unit
    if len(pairs) < 2:
        return []
    search = 0.02 / mm_per_unit()
    worst, bent = 0.0, 0.0
    parts = [fm.Part("S", S) for S, _T in pairs]
    for p, (_S, T) in zip(parts, pairs):
        p.result = T
    rows = []                                               # the four edges of each patch, at the same places of both references
    x = np.linspace(0.0, 1.0, 9)
    for p in parts:
        (a, b), (c, d) = fm.span(p.g[2], p.g[0]), fm.span(p.g[3], p.g[1])
        (a1, b1), (c1, d1) = fm.span(p.result[2], p.result[0]), fm.span(p.result[3], p.result[1])
        for at in ([(0.0, q) for q in x], [(1.0, q) for q in x], [(q, 0.0) for q in x], [(q, 1.0) for q in x]):
            P, N = fm.core().surface_eval(p.g, [(a + s * (b - a), c + t * (d - c)) for s, t in at])
            Q, M = fm.core().surface_eval(p.result, [(a1 + s * (b1 - a1), c1 + t * (d1 - c1)) for s, t in at])
            rows.append([np.array(y) for y in (P, Q, N, M)])
    for i, (P, Q, N, M) in enumerate(rows):
        for R, V, O, L in rows[i + 1:]:
            for way in (1, -1):
                if np.linalg.norm(P - R[::way], axis=1).max() <= search:
                    worst = max(worst, float(np.linalg.norm(Q - V[::way], axis=1).max()))
                    bent = max(bent, *(float(np.degrees(np.arcsin(min(1.0, np.linalg.norm(np.cross(y, z[::way]), axis=1).max())))) for y, z in ((N, O), (M, L))))
    return ([f"the modified references are {worst * mm_per_unit():.3g} mm apart where the references meet"] if worst > search else []) + \
        ([f"the reference patches meet at an angle ({bent:.2g} degrees): surfaces that run across that edge get a kink and may not stay together"] if bent > 0.5 else [])


_kept = {"key": None}      # the last run: what went in (all but the points), the points, the objects' names, Parts, the joints' numbers, notes
AS_ONE = 0.25              # moved together: within this part of the tolerance (Blender keeps places in single precision: 0.00003 mm at 0.5 m)


def _together(P, Q, most):
    """(R, d) with Q = P R^T + d for all points within `most`: a move or a turn of the whole; else None."""
    if P.shape != Q.shape:
        return None
    D = Q - P
    d = (D.min(axis=0) + D.max(axis=0)) / 2
    if np.linalg.norm(D - d, axis=1).max() <= most:
        return np.eye(3), d
    p, q = P.mean(axis=0), Q.mean(axis=0)
    U, _s, Vt = np.linalg.svd((P - p).T @ (Q - q))
    R = Vt.T @ np.diag([1.0, 1.0, np.sign(np.linalg.det(Vt.T @ U.T))]) @ U.T
    d = q - R @ p
    return (R, d) if np.linalg.norm(P @ R.T + d - Q, axis=1).max() <= most else None


def _went(part, name, place):
    """A Part of the run kept, for the object `name`, its result taken along by `place` (R, d; None: as it is)."""
    out = copy.copy(part)
    out.name = name
    if place is not None:
        i, g, (R, d) = 2 if part.kind == "C" else 6, list(part.result), place
        P = np.asarray(g[i], dtype=np.float64)
        g[i] = [tuple(p) for p in ((P @ R.T if (R != np.eye(3)).any() else P) + d).tolist()]
        out.result = tuple(g)
    return out


def carried(spec, own=None):
    """({object name: Part}, the joints' numbers, notes) of a run (own: of this object alone, for its history). The last run is kept: the copies
    of one run are built one after the other, and objects copied by Blender have the same geometry under other names. In history what is moved or
    turned as one (a drag of a grille with its copies and references) takes the kept shapes along (2026-12-27: until then every step of the mouse
    was a run of 3 s)."""
    obs = [bpy.data.objects.get(n) for n in spec["feature"]]
    for n, o in zip(spec["feature"], obs):
        if o is None:
            raise ValueError(f"{n} is missing")
    refs = [bpy.data.objects.get(n) for p in spec["pairs"] for n in p]
    names, geo = [*spec["feature"], *(n for p in spec["pairs"] for n in p)], [_world(o) if o is not None and _kind(o) else None for o in [*obs, *refs]]
    at = [i for i, g in enumerate(geo) if g is not None]
    points = lambda g: 2 if len(g) == 4 else 6              # (a curve's or a surface's tuple)
    P = np.concatenate([np.asarray(geo[i][points(geo[i])], dtype=np.float64).reshape(-1, 3) for i in at]) if at else np.zeros((0, 3))
    key = json.dumps([[spec.get(k) for k in (*OPTIONS, "tip")], len(obs), [[names.index(n), e] for n, e in spec.get("edges") or () if n in spec["feature"]],
                      bpy.context.scene.unit_settings.scale_length,
                      [np.round(t, 4).tolist() if a is not None and b is not None and (t := _turn(a, b)) is not None else None for a, b in zip(refs[::2], refs[1::2])],
                      [[g and [x for j, x in enumerate(g) if j != points(g)], o is not None and _loops(o)] for g, o in zip(geo, [*obs, *refs])]])
    if key == _kept["key"] and (names == _kept["names"] or not _kept["value"][2]):          # (the notes name objects)
        parts, numbers, said = _kept["value"]
        place = None
        if not np.array_equal(P, _kept["points"]):
            place = _together(_kept["points"], P, AS_ONE * spec["tolerance"]) if own else None
            parts = parts if place is not None else None
        if parts is not None:
            return {n: _went(p, n, place) for n, p in zip(spec["feature"], parts) if own in (None, n)}, numbers, said
    from .units import mm_per_unit
    field, said = field_of(spec)
    parts = [fm.Part(_kind(o), _world(o), _loops(o), o.name) for o in obs]
    tol = max(spec["tolerance"], 1e-9 * field.size)
    past = [p for p in parts if fm.past_point(p, field)] if spec.get("tip") and not spec["keep_structure"] else []
    field.kinked = field.kinked or bool(past)
    numbers = fm.carry(parts, field, tol, spec["max_degree"], spec["keep_structure"], 0.02 / mm_per_unit())
    for p in past:
        if not p.fine(tol):
            raise ValueError(f"{p.name} reaches beyond the point the reference comes together in: there is no shape to follow there")
    _kept.update(key=key, points=P, names=names, value=(parts, numbers, said))
    return {p.name: p for p in parts}, numbers, said


def _finite(part):
    if not np.isfinite(np.asarray(part.result[2 if part.kind == "C" else 6], dtype=np.float64)).all():
        raise ValueError(f"{part.name}: no shape found (is the reference folded there?)")


def _degrees(part, new):
    d = part.degree if new else [d for _k, d in part.old]
    return " x ".join(map(str, d))


def more_spans(parts):
    """Those with more spans than before."""
    return [p for p in parts if any(b > a for a, b in p.spans())]


def report(part, mm):
    text = f"FDesign: degree {_degrees(part, False)}" + (f" -> {_degrees(part, True)}" if part.raised() else "")
    if more_spans([part]):
        text += f", spans {' x '.join(str(a) for a, _b in part.spans())} -> {' x '.join(str(b) for _a, b in part.spans())}"
    return text + f", {part.off * mm:.2g} mm from the exact shape"


def compute(spec):
    """The copy of spec["own"] built again (history): (tuple, note, trim loops or None)."""
    from .units import mm_per_unit
    part = carried(spec, spec["own"])[0][spec["own"]]
    _finite(part)
    return part.result, report(part, mm_per_unit()), part.loops or None


def update_curve(ob, spec):
    from .curveedit import replace_curve
    replace_curve(ob, compute(spec)[0])


def _write(ob, part, mm):
    """The carried shape put into an object, its place and trims kept; what follows it is told later."""
    from . import REPORT_KEY, rebuild_display, to_local
    if part.kind == "S":
        from .degree_ui import write_surface
        g = part.result
        write_surface(ob, (*g[:6], to_local(ob, g[6]), g[7]))
        rebuild_display(ob)
    else:
        from .curves import rebuild_display as show, write_curve
        deg, k, P, w = part.result
        write_curve(ob, (deg, list(k), to_local(ob, P), w))
        show(ob)
    ob[REPORT_KEY] = report(part, mm)


def summary(parts, numbers, mm):
    """What a run did, in lines."""
    high = [p for p in parts if any(e > d for (_k, d), e in zip(p.old, p.degree))]
    more = more_spans(parts)
    top = lambda ps, new: max(max(p.degree) if new else max(d for _k, d in p.old) for p in ps)
    out = [f"Degree raised on {len(high)} of {len(parts)}: up to {top(high, False)} before, {top(high, True)} now" if high
           else f"Degrees of all {len(parts)} kept"]
    if more:
        most = max((b, a) for p in more for a, b in p.spans() if b > a)
        out.append(f"{sum(b - a for p in more for a, b in p.spans())} spans added on {len(more)} of {len(parts)}, at most {most[1]} -> {most[0]} in one direction")
        out.append("Fewer spans: a larger Tolerance, or references with fewer spans")
    out.append(f"Largest deviation from the exact shape {max(p.off for p in parts) * mm:.2g} mm")
    if numbers["joints"]:
        (g0, g1), (a0, a1) = numbers["gap"], numbers["angle"]
        out.append(f"Largest gap at {numbers['joints']} joints {g0 * mm:.2g} -> {g1 * mm:.2g} mm")
        if any(p.smooth for p in parts):
            out.append(f"Smooth joints: angle {a0:.2g} -> {a1:.2g} degrees")
    return out


def degree_table(parts, most=6):
    """[(degrees before -> after, how many)], the most frequent first."""
    seen = {}
    for p in parts:
        k = f"{_degrees(p, False)} -> {_degrees(p, True)}" if p.raised() else f"{_degrees(p, False)} kept"
        seen[k] = seen.get(k, 0) + 1
    rows = sorted(seen.items(), key=lambda x: -x[1])
    return [f"{k}  ({n})" for k, n in rows[:most]] + ([f"... {len(rows) - most} more"] if len(rows) > most else [])


# --------------------------------------------------------------------------- the operator

HIDDEN = {"default": "", "options": {'HIDDEN', 'SKIP_SAVE'}}


class SURFCORE_OT_fdesign(_Move, bpy.types.Operator):
    """FDesign: curves and surfaces on or near a reference surface change the way the reference was changed. Pick them all, then click the
    reference and the modified reference; what met still meets, the degrees go up as far as that needs. Not an Alias tool"""
    bl_idname = "surfcore.fdesign"
    bl_label = "FDesign"
    bl_options = {'REGISTER', 'UNDO'}
    FIRST, SETS, again = "reference", {"objects", "pairs", "fixed", "said"}, False
    SWITCHES = {"Rotation": "rotation", "Alignment": "alignment", "Duplicate": "duplicate", "Keep Structure": "keep_structure", "Tangent": "tangent"}

    factor: FloatProperty(name="Factor", default=1.0, soft_min=-2.0, soft_max=2.0, precision=3, options={'SKIP_SAVE'},
                          description="How much of the reference's change is taken: 1 all of it, 0 nothing, -1 the opposite (springback)")
    rotation: BoolProperty(name="Rotation", default=True, description="On: the geometry turns with the reference, its distance and angle to it stay. "
                                                                      "Off: every point is only moved by as much as the reference below it")
    alignment: BoolProperty(name="Alignment", default=True, description="U, V and the normal of the modified reference are taken the way they run on the "
                                                                        "reference (off: a reference that runs another way mirrors or flips the geometry)")
    duplicate: BoolProperty(name="Duplicate", default=False, description="Changed copies; the objects stay as they are")
    history: BoolProperty(name="Create History", default=True, description="With Duplicate: the copies follow when the originals or the references change")
    tolerance: FloatProperty(name="Tolerance", default=1e-6, min=0.0, unit='LENGTH', precision=6, description="Largest deviation of every curve and "
                             "surface from the exact shape; two surfaces that met are at most twice as far apart afterwards")
    max_degree: IntProperty(name="Max. Degree", default=9, min=1, max=fm.TOP_DEGREE, description="Degrees are raised to this at most to reach the "
                            "tolerance; where that is not enough spans are added (Alias works up to 9)")
    keep_structure: BoolProperty(name="Keep Structure", default=False, description="Degrees and spans stay as they are; the surfaces may then no "
                                                                                   "longer meet (the gap is reported)")
    tangent: BoolProperty(name="Tangent", default=True, description="At Fixed Edges the tangent planes stay as well. Off: the surfaces may turn there; "
                                                                    "others that run past the edge get a crease and may not stay together")
    fade: FloatProperty(name="Fade Range", default=0.0, min=0.0, unit='LENGTH', description="How far from a fixed edge the full change is reached; "
                                                                                            "0: over the patch of the edge")
    objects: StringProperty(**HIDDEN)
    pairs: StringProperty(description='[["reference", "modified reference"], ...]', **HIDDEN)
    fixed: StringProperty(description='[["surface", "U0" | "U1" | "V0" | "V1"], ...]', **HIDDEN)
    said: StringProperty(**HIDDEN)

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def draw(self, context):
        col = self.layout.column()
        for n in ("factor", "rotation", "alignment", "duplicate"):
            col.prop(self, n)
        if self.duplicate:
            col.prop(self, "history")
        col.prop(self, "keep_structure")
        sub = col.column()
        sub.enabled = not self.keep_structure
        sub.prop(self, "tolerance")
        sub.prop(self, "max_degree")
        if self.fixed not in ("", "[]"):
            col.prop(self, "tangent")
            col.prop(self, "fade")
        for line in json.loads(self.said or "[]"):
            col.label(text=line)

    def spec(self, names=None):
        s = {n: getattr(self, n) for n in OPTIONS}
        s["pairs"], s["edges"] = json.loads(self.pairs or "[]"), json.loads(self.fixed or "[]")
        s["tip"] = True                                     # (since 2026-12-27: `past_point`)
        used = {n for p in s["pairs"] for n in p}
        s["feature"] = [n for n in (json.loads(self.objects or "[]") if names is None else names) if n not in used]
        return s

    def execute(self, context):
        from .units import mm_per_unit
        context.view_layer.update()                         # (stale after the options window's undo)
        self.said = ""
        spec, said = self.spec(), []
        if self.objects:
            obs, others = [o for o in (bpy.data.objects.get(n) for n in spec["feature"]) if _kind(o)], 0
        else:
            from .picking import to_transform
            obs, others = geometry(to_transform(context))
            used = {n for p in spec["pairs"] for n in p}
            obs = [o for o in obs if o.name not in used]
        names = {o.name for o in obs}
        on = {o.name: _host(o) for o in obs if _host(o)}    # curves on surface: they lie on their surface as it changes
        left = [n for n, h in on.items() if h not in names]
        go = [o for o in obs if o.name not in on or self.duplicate and o.name in left]
        if others:
            said.append(f"{others} picked object(s) are neither curves nor surfaces: left out")
        if left and not self.duplicate:
            said.append(f"{', '.join(left)}: a curve on surface moves with its surface, which is not picked")
        if not go or not spec["pairs"]:
            self.report({'INFO'}, "FDesign: " + "; ".join(said or ["pick curves or surfaces, then click the reference and the modified reference"]))
            return {'CANCELLED'}
        linked = next((o for o in go if o.library is not None), None)
        if linked is not None and not self.duplicate:       # (as GExtrap: what is changed there is gone when the file is opened again)
            self.report({'WARNING'}, f"FDesign: {linked.name} belongs to a reference file and cannot be changed")
            return {'CANCELLED'}
        spec["feature"] = [o.name for o in go]
        try:
            parts, numbers, more = carried(spec)
            for p in parts.values():
                _finite(p)
        except (ValueError, np.linalg.LinAlgError) as e:
            self.report({'WARNING'}, f"FDesign: {e}")
            return {'CANCELLED'}
        said += more
        self.objects = json.dumps([o.name for o in obs])
        mm = mm_per_unit(context.scene)
        made = self._copies(context, spec, go, on, parts, mm) if self.duplicate else self._change(go, parts, mm, said)
        done = [parts[o.name] for o in go]
        lines = summary(done, numbers, mm)
        off = [p for p in done if p.off > max(self.tolerance, 1e-9) * 1.0001]
        if off and not self.keep_structure:
            said.append(f"not within Tolerance: {', '.join(p.name for p in off[:3])}{' ...' if len(off) > 3 else ''}")
        self.said = json.dumps(lines + degree_table(done) + said)
        from .surfedit import _select
        _select(context, made)
        bad = (off and not self.keep_structure) or any(w in s for s in said for w in ("apart", "another way", "at an angle"))
        self.report({'WARNING'} if bad else {'INFO'}, f"FDesign: {len(made)} object(s){' copied' if self.duplicate else ''}. " + ". ".join(lines + said))
        return {'FINISHED'}

    def _change(self, obs, parts, mm, said):
        from . import follow, names_in_use
        lost = 0
        for o in obs:
            had = [k for k in OLD_HISTORY if k in o]
            lost += any(k in had for k in ("sc_build", "sc_trim_history", "sc_align", "sc_blend", "sc_sblend", "sc_corner"))
            for k in had:
                del o[k]
        for o in obs:
            _write(o, parts[o.name], mm)
        if lost:
            said.append(f"construction history of {lost} object(s) ended (Duplicate keeps it)")
        follow([o.name for o in obs if _kind(o) == "C"], [o.name for o in obs if _kind(o) == "S"], names_in_use())
        return obs

    def _copies(self, context, spec, obs, on, parts, mm):
        from .arrays import duplicate
        from .surfedit import copy_cos_to
        from .surftools import BUILD_KEY
        refs = [n for p in spec["pairs"] for n in p]
        spec = {**spec, "surfaces": refs + [o.name for o in obs if _kind(o) == "S"], "curves": [o.name for o in obs if _kind(o) == "C"]}
        made = {}
        for i, o in enumerate(obs):
            c = duplicate(o)
            c.name = o.name + "_fdesign"
            _write(c, parts[o.name], mm)
            if self.history:
                c[BUILD_KEY] = json.dumps({"tool": "FDESIGN" if _kind(o) == "S" else "FDESIGN_CURVE", "own": o.name, "idx": i, **spec})     # (idx: Query Edit tells the copies apart by it)
            made[o.name] = c
        context.view_layer.update()
        for n, host in on.items():                          # picked curves on the surfaces: on the copies as well
            if n not in made and host in made:
                copy_cos_to(context, bpy.data.objects[n], made[host])
        return list(made.values())

    # ----------------------------------------------------------------------- the step in the view

    def invoke(self, context, event):
        self.whole, self.done_pairs, self.ref, self.edges, self.lines_now = [], [], "", [], None
        return self.start(context)

    def modal(self, context, event):
        return _Move.modal(self, context, event)

    def take_picks(self, context):
        from .picking import to_transform
        obs, _others = geometry(to_transform(context))
        if obs:
            context.view_layer.update()
            self.whole, self.stage = [o.name for o in obs], self.FIRST
            self.sort()
        return bool(obs)

    def sort(self):
        """The geometry: what was picked, without the references clicked since."""
        used = {n for p in self.done_pairs for n in p} | {self.ref}
        self.names = [n for n in self.whole if n not in used]
        self.was = dict.fromkeys(self.names)

    def renamed(self, names):
        def new(n):
            return names.get(n, n)
        _Move.renamed(self, names)
        self.whole, self.ref = [new(n) for n in self.whole], new(self.ref)
        self.done_pairs, self.edges = [[new(n) for n in p] for p in self.done_pairs], [[new(n), e] for n, e in self.edges]

    def restore(self, context):
        """(nothing was changed: the step only draws)"""

    def done(self, context):
        self.end(context)
        self.objects, self.pairs, self.fixed = (json.dumps(x) for x in (self.names, self.done_pairs, self.edges))
        return self.execute(context)

    def show(self, context):
        """The exact shape of the geometry, as lines."""
        self.lines_now, self.note = None, ""
        self.sort()
        if not self.done_pairs or not self.names:
            return
        self.pairs, self.fixed = json.dumps(self.done_pairs), json.dumps(self.edges)
        try:
            field, said = field_of(self.spec(self.names))
        except (ValueError, np.linalg.LinAlgError) as e:
            self.note = str(e)
            return
        rows = [q for q in (_outline(bpy.data.objects[n]) for n in self.names) if len(q)]
        if not rows:
            return
        P = np.concatenate(rows).reshape(-1, 3)
        P = P + field.moves(P)
        self.lines_now = [tuple(p) for p in P[np.isfinite(P).all(axis=1).reshape(-1, 2).all(axis=1).repeat(2)].tolist()]
        self.note = "; ".join(said)

    def ask(self):
        if self.stage == "modified":
            return f"click the modified reference surface of {self.ref}"
        if self.stage == "edges":
            return f"click patch edges that must not move ({len(self.edges)} now; again: free)   Fixed Edges: back   Enter: done"
        if self.done_pairs:
            return "Enter: done, or type a factor (now %.4g) and Enter, or click another reference (a reference of several patches)" % self.factor
        return f"{len(self.names)} object(s) to change; click the reference surface   Ctrl+click: the front one, also if it is picked"

    def prompt(self, context):
        if self.stage == "pick":
            context.workspace.status_text_set("FDesign: pick everything that is to change (a box drag adds), or All Visible, then Enter   Esc: cancel")
        else:
            _Move.prompt(self, context)

    def buttons(self):
        if self.stage == "pick":
            return ["All Visible"], set()
        on = {n for n, k in self.SWITCHES.items() if getattr(self, k)} | ({"Fixed Edges"} if self.stage == "edges" else set())
        names = ["Rotation", "Alignment", "Duplicate", "Keep Structure"]
        if not self.done_pairs:
            return names, on
        return ["Remove Last", "Fixed Edges", *(["Tangent"] if self.edges else []), *names, "Done"], on | {"Done"}

    def picking(self, context, event):
        from .prompts import _viewport_at
        view = _viewport_at(context, event)
        if event.type == 'LEFTMOUSE' and event.value == 'PRESS' and view is not None and view[1] == self.area:
            m = (event.mouse_x - view[2].x, event.mouse_y - view[2].y)
            if any(x <= m[0] <= x + w and y <= m[1] <= y + h for _n, x, y, w, h in _layout_buttons(context, view[2], self.area, self.buttons()[0])):
                self.whole = everything(context)
                if self.whole:
                    self.stage = self.FIRST
                    self.sort()
                else:
                    self.report({'INFO'}, "FDesign: there are no curves or surfaces")
                self.prompt(context)
                self.redraw(context)
                return {'RUNNING_MODAL'}
        return _Move.picking(self, context, event)

    def press(self, context, name):
        self.note = ""
        if name == "Done":
            if not self.done_pairs:
                self.report({'INFO'}, f"FDesign: {self.ask()}")
                return None
            if not self.names:
                self.note = "nothing is left to change besides the references"
                return None
            return self.done(context)
        if name == "Remove Last":
            self.remove(context)
        elif name == "Fixed Edges":
            self.stage = self.FIRST if self.stage == "edges" else "edges"
            self.ref = ""
            self.show(context)
        else:
            k = self.SWITCHES[name]
            setattr(self, k, not getattr(self, k))
            if k in ("rotation", "alignment", "tangent"):
                self.show(context)
        return None

    def click(self, context, mouse, event):
        if self.stage == "edges":
            self.click_edge(context, mouse)
            return
        ob = self.surface_at(context, mouse, event.ctrl)
        if ob is None:
            self.note = "no surface there"
            return
        if self.stage == self.FIRST:
            self.ref, self.stage = ob.name, "modified"
            self.sort()
        else:
            self.done_pairs.append([self.ref, ob.name])
            self.ref, self.stage = "", self.FIRST
            self.show(context)

    def surface_at(self, context, mouse, front):
        """The surface under the mouse that is no reference yet: behind the picked geometry, which may hide the reference; front, or where
        there is no other: a picked one."""
        from .borders import border_hits
        from .poi import GRAB
        used = {n for p in self.done_pairs for n in p} | {self.ref}
        for skip in (used,) if front else (used | set(self.names), used):
            keep = (lambda o, skip=skip: _kind(o) == "S" and o.name not in skip)
            got = _ray(context, mouse, keep)
            if got is not None:
                return got[0]
            got = next((cage for _d, cage, _p in border_hits(context, mouse, keep, GRAB)), None)
            if got is not None:
                return got
        return None

    def click_edge(self, context, mouse):
        from mathutils import Vector
        from . import viewmath as view3d_utils
        from .edges import EDGES, _seg_dist, edge_points
        best, m = (EDGE_PX, None), Vector(mouse)
        for n in self.names:
            ob = bpy.data.objects[n]
            if _kind(ob) != "S":
                continue
            S = _world(ob)
            for e in EDGES:
                pts = [view3d_utils.location_3d_to_region_2d(context.region, context.region_data, Vector(p)) for p in edge_points(S, e, 25)]
                d = min((_seg_dist(m, a, b) for a, b in zip(pts, pts[1:]) if a is not None and b is not None), default=EDGE_PX)
                if d < best[0]:
                    best = d, [n, e]
        if best[1] is None:
            self.note = "no patch edge there"
            return
        if _loops(bpy.data.objects[best[1][0]]):
            self.note = "the edges of a trimmed surface cannot be fixed"
            return
        self.edges = [x for x in self.edges if x != best[1]] if best[1] in self.edges else [*self.edges, best[1]]
        self.show(context)

    def take_typed(self, context):
        text, self.typed = self.typed, ""
        try:
            self.factor = float(text.replace(",", "."))
        except ValueError:
            self.note = f"{text} is no number (the factor)"
            return
        self.show(context)

    def remove(self, context):
        if self.stage == "edges":
            if self.edges:
                self.edges.pop()
            else:
                self.stage = self.FIRST
        elif self.stage == "modified":
            self.ref, self.stage = "", self.FIRST
        elif self.done_pairs:
            self.ref, self.stage = self.done_pairs.pop()[0], "modified"
        else:
            self.stage, self.whole = "pick", []
        self.show(context)

    def draw_3d(self):
        if self.stage == "pick":
            return
        pairs = [*self.done_pairs, *([[self.ref, None]] if self.ref else [])]
        for a, b in pairs:
            for n, colour in ((a, START), (b, TARGET)):
                ob = bpy.data.objects.get(n) if n else None
                if ob is not None:
                    self.lines(_net(ob), colour)
        if self.lines_now:
            self.lines(self.lines_now, SHOWN)
        from .edges import edge_points
        for n, e in self.edges:
            ob = bpy.data.objects.get(n)
            if ob is not None:
                P = edge_points(_world(ob), e, 25)
                self.lines([q for ab in zip(P, P[1:]) for q in ab], FIXED)

    def draw_2d(self, sh):
        if self.stage == "pick":
            return
        for i, (a, b) in enumerate([*self.done_pairs, *([[self.ref, None]] if self.ref else [])]):
            for n, colour, name, side in ((a, START, "Reference", 0), (b, TARGET, "Modified", 1)):
                ob = bpy.data.objects.get(n) if n else None
                if ob is not None:
                    self.spot(sh, _net(ob, side), colour, f"{name}{f' {i + 1}' if len(self.done_pairs) > 1 else ''}: {n}")


def _segments(P):
    P = np.asarray(P, dtype=np.float64)
    return np.stack([P[:-1], P[1:]], axis=1).reshape(-1, 3)


def _outline(ob):
    """Line segments that show a curve or surface: its edges or trims, and the middle isoparms of an untrimmed one."""
    g = _world(ob)
    sc = fm.core()
    if _kind(ob) == "C":
        return _segments(fm.curve_points(g, 65))
    loops = _loops(ob)
    if loops:
        return np.concatenate([_segments(sc.surface_eval(g, [tuple(q) for q in np.vstack([lp, lp[:1]]).tolist()])[0])
                               for lp in fm._divided(loops, g, 1.0 / 32)])
    (a, b), (c, d) = fm.span(g[2], g[0]), fm.span(g[3], g[1])
    x = np.linspace(0.0, 1.0, 17)
    rows = [[(a + s * (b - a), c + q * (d - c)) for q in x] for s in (0.0, 0.5, 1.0)] + [[(a + q * (b - a), c + s * (d - c)) for q in x] for s in (0.0, 0.5, 1.0)]
    return np.concatenate([_segments(sc.surface_eval(g, r)[0]) for r in rows])


_nets = {}


def _net(ob, corner=None):
    """A reference's lines, or its first or last corner for its name: two references often lie over each other (kept while the CVs stay: it is
    drawn again and again)."""
    key = (ob.name, hash(bytes(memoryview(np.asarray(ob["sc_cv"], dtype=np.float64)))), tuple(x for r in ob.matrix_world for x in r))
    if key not in _nets:
        if len(_nets) > 32:
            _nets.clear()
        g = _world(ob)
        (a, b), (c, d) = fm.span(g[2], g[0]), fm.span(g[3], g[1])
        _nets[key] = ([tuple(p) for p in _outline(ob).tolist()], [tuple(p) for p in fm.core().surface_eval(g, [(a, c), (b, d)])[0]])
    return _nets[key][0] if corner is None else _nets[key][1][corner]


def register():
    from .prompts import prepare
    bpy.utils.register_class(prepare(SURFCORE_OT_fdesign))


def unregister():
    bpy.utils.unregister_class(SURFCORE_OT_fdesign)
