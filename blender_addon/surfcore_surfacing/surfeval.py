# SPDX-License-Identifier: GPL-3.0-or-later
"""Evaluate > Surface Evaluate, after Alias 2027: Highlights, Curvature, Contour and Horizon create curves on surface.

Defaults: Alias' mo_surface_cos_eval_* (alias_ref/ui/tool_option_defaults.json), the options' meaning: Alias' help. Highlights'
lights and where the tools start were compared with Alias 2027.1; the rest was not. The conditions (P a surface point, N its normal):

    Contour     the section with the plane through Plane Origin: (P - O) . n = 0
    Horizon     Orthogonal: N . d = 0; Perspective: N . (P - V) = 0 (V the View Point)
    Curvature   the curvature (Mean, Gaussian, Princ. Min / Max as the Curvature Evaluation shade has them) = Curvature Value
    Highlights  the highlight lines of line lights: the surface normal, as a line, meets the light. With a Light Width the two
                lines where it passes the light at half the width. Open with Alias: how the light lies to its Light Direction.
                Alias 2027.1 (2026-12-21, alias_check/SURFACE_EVALUATE_2027.md): the light is the line through Light Origin
                along Light Direction; more lights lie beside it, Light Spacing apart, along -X of the least turn that takes
                Z onto Light Direction (histories made before keep the light along the frame's X)
    Light Origin, Plane Origin and View Point start at the centre of the picked surfaces' CV box (Alias)

isocurves.contour_uv traces the lines; here their ends are put on the trim's edges. With Create History (Alias: on) the curves
follow their surface (history "SURFEVAL"): traced again, matched with the lines there are; a line that is gone hides its curve,
one that is new gets a curve. The trim is the one from when the curves were made: the surface can be trimmed with them.

Control Options and buttons (Alias 2027's help): Auto Update off: changed options wait for Update; Undo All takes the curves of this
run away (the tool stays, the next change or Update builds them again); Next ends the work on these surfaces and asks for new ones.
Vector/Plane/Point (Horizon: Point, Vector): the name of a construction object that places the tool, once, when it is entered.
Visual (Highlights): polylines (key "sc_visual") within Display Tolerance of the lines instead of curves on surface; they can be
picked and deleted, no tool takes them, Light Width has no effect on them. With Create History they follow the surface too. Not
compared with Alias: Visual, what Undo All does after Next (here: only the surfaces since Next).
"""
import json
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty, StringProperty
from mathutils import Euler

from .isocurves import contour_uv

TOL_MM = 0.001              # the chords' distance from the line (Alias' tolerance of the shades' curves)
HIDDEN = "sc_eval_gone"     # a curve whose line the surface has not any more (hidden until it has it again)
SIG = "sc_eval_sig"         # the surface and settings the curves were last traced for
VISUAL = "sc_visual"        # a fast polyline of Visual: {"surface", "uv"}


def _sc():
    from . import sc
    return sc


def _least_turn(z):
    """The rotation (columns X, Y, Z) that takes Z onto z by the least turn (Alias' light frame, 2027.1); z = -Z: half a
    turn about X."""
    z = np.asarray(z, dtype=np.float64) / np.linalg.norm(z)
    c = z[2]
    if c < -1.0 + 1e-12:
        return np.diag([1.0, -1.0, -1.0])
    a = np.array([-z[1], z[0], 0.0])                 # Z x z (length sin)
    K = np.array([[0.0, -a[2], a[1]], [a[2], 0.0, -a[0]], [-a[1], a[0], 0.0]])
    return np.eye(3) + K + K @ K / (1.0 + c)


def _unit(v):
    v = np.asarray(v, dtype=np.float64)
    n = float(np.linalg.norm(v))
    if n < 1e-12:
        raise ValueError("the direction is zero")
    return v / n


# --------------------------------------------------------------------------- the conditions

def conditions(S, spec, mm):
    """The functions whose zero lines the tool draws on the world-space surface S: [(keywords of contour_uv, number)]."""
    P = np.asarray(S[6], dtype=np.float64)
    size = float(np.ptp(P, axis=0).max())
    kind = spec["kind"]
    if kind == "CONTOUR":
        o, n = np.array(spec["origin"]), _unit(spec["normal"])
        far = float(np.abs((P - o) @ n).max()) + size
        return [({"field": lambda Q, N: (Q - o) @ n, "snap": 1e-12 * far}, 0)]
    if kind == "HORIZON":
        if spec["type"] == "ORTHOGONAL":
            d = _unit(spec["direction"])
            return [({"field": lambda Q, N: N @ d, "snap": 1e-12}, 0)]
        v = np.array(spec["point"])

        def seen(Q, N):
            w = Q - v
            return np.einsum("ij,ij->i", N, w) / np.maximum(np.linalg.norm(w, axis=1), 1e-300)
        return [({"field": seen, "snap": 1e-12}, 0)]
    if kind == "HIGHLIGHTS":
        o, x, y = (np.array(spec[k]) for k in ("origin", "along", "beside"))

        def light(a, off):
            """The distance at which the normal's line passes the light (signed) less off, times the sine between them."""
            def f(Q, N):
                c = np.cross(x, N)
                return np.einsum("ij,ij->i", c, a - Q) - off * np.linalg.norm(c, axis=1)
            return f
        far = float(np.abs(P - o).max()) + size
        n, w = spec["count"], spec["width"] if spec["count"] == 1 and not spec.get("visual") else 0.0
        offs = [(o, 0.5 * w), (o, -0.5 * w)] if w > 0.0 else [(o + y * spec["spacing"] * i, 0.0) for i in range(n)]
        return [({"field": light(a, off), "snap": 1e-12 * far}, i) for i, (a, off) in enumerate(offs)]
    # the curvature in 1/mm (Gaussian 1/mm^2), by the visual normal as the shade
    gauss = spec["type"] == "GAUSS"
    unit = mm * mm if gauss else mm
    want = float(spec["value"]) * unit * (-1.0 if spec.get("opposite") and not gauss else 1.0)
    (u0, u1), (v0, v1) = ends(S)
    some = [(float(a), float(b)) for a in np.linspace(u0, u1, 13)[1:-1] for b in np.linspace(v0, v1, 13)[1:-1]]
    big = float(np.abs(_sc().surface_curvature(S, some, "PMAX")).max())
    big = max(big * big if gauss else big, abs(want))

    def bend(uv):
        return np.array(_sc().surface_curvature(S, [tuple(q) for q in uv.tolist()], spec["type"])) - want
    return [({"field": None, "value": bend, "snap": max(1e-9 * big, 1e-300), "per_span": 12}, 0)]


# --------------------------------------------------------------------------- lines on the surface

def ends(S):
    """((u0, u1), (v0, v1)) of a surface."""
    return (float(S[2][S[0]]), float(S[2][-S[0] - 1])), (float(S[3][S[1]]), float(S[3][-S[1] - 1]))


def value_of(S, how):
    """The condition as a function of (u, v) points."""
    def f(uv):
        uv = np.atleast_2d(np.asarray(uv, dtype=np.float64))
        if how.get("value") is not None:
            return np.asarray(how["value"](uv))
        P, N = _sc().surface_eval(S, [tuple(q) for q in uv.tolist()])
        N = np.asarray(N, dtype=np.float64)
        N = N / np.maximum(np.linalg.norm(N, axis=1), 1e-300)[:, None]
        return np.asarray(how["field"](np.asarray(P, dtype=np.float64), N))
    return f


def border_lines(S, how, lines):
    """A border that lies on the condition from end to end (a half cylinder's two sides for Horizon) is a line, whatever side
    the rest is on: the traced lines along such a border are replaced by the border itself."""
    f, dom = value_of(S, how), ends(S)
    none = 1e3 * how["snap"]
    out = list(lines)
    size = float(np.ptp(np.asarray(S[6], dtype=np.float64), axis=0).max())
    taken = []                                          # the borders' points: a closed surface's two seam borders are one line
    for c in (0, 1):
        lo, hi = dom[c]
        t = np.linspace(*dom[1 - c], 65)
        for fixed, inward in ((lo, 1e-2), (hi, -1e-2)):
            uv = np.empty((65, 2))
            uv[:, c], uv[:, 1 - c] = fixed, t
            inner = uv.copy()
            inner[:, c] += inward * (hi - lo)
            if np.abs(f(uv)).max() > none or np.abs(f(inner)).max() <= none:
                continue                                # (the second: the whole surface lies on it there)
            out = [q for q in out if np.abs(np.asarray(q)[:, c] - fixed).max() > 1e-3 * (hi - lo)]
            P = np.asarray(_sc().surface_eval(S, [tuple(x) for x in uv.tolist()])[0], dtype=np.float64)
            if any(np.abs(P - Q).max() <= 1e-9 * size for Q in taken):
                continue
            taken.append(P)
            out.append([tuple(x) for x in uv.tolist()])
    return out


def clip_line(line, loops, f, dom):
    """The parts of a (u, v) polyline inside the trim (even-odd over the loops), each end on the trim's edge where the
    condition f is zero."""
    from .diagnose import inside
    if not loops:
        return [line]
    L = np.asarray(line, dtype=np.float64)
    last = len(L) - 1.0
    closed = len(L) > 3 and np.abs(L[0] - L[-1]).max() < 1e-9
    A, B = [], []
    for lp in loops:
        q = np.asarray(lp, dtype=np.float64)[:, :2]
        q = q if np.array_equal(q[0], q[-1]) else np.vstack([q, q[:1]])
        A.append(q[:-1])
        B.append(q[1:])
    A, D = np.vstack(A), np.vstack(B) - np.vstack(A)
    size = np.array([dom[0][1] - dom[0][0], dom[1][1] - dom[1][0]])

    def on_edge(i, s):
        """The place of the condition on loop leg i, near its point s."""
        def p(x):
            return A[i] + x * D[i]
        h = 1e-4 * float(size.max()) / max(float(np.abs(D[i]).max()), 1e-300)
        for _ in range(8):
            lo, hi = max(s - h, 0.0), min(s + h, 1.0)
            fl, fh = f([p(lo), p(hi)])
            if fl * fh <= 0.0:
                for _k in range(60):
                    m = 0.5 * (lo + hi)
                    fm = f([p(m)])[0]
                    if (fm <= 0.0) == (fl <= 0.0):
                        lo, fl = m, fm
                    else:
                        hi = m
                return p(0.5 * (lo + hi))
            h *= 2.0
        return p(s)

    def place(x):
        k = min(int(x), len(L) - 2)
        return L[k] + (x - k) * (L[k + 1] - L[k])
    cuts = []                                           # (place on the line, point)
    for k in range(len(L) - 1):
        d = L[k + 1] - L[k]
        den = d[0] * D[:, 1] - d[1] * D[:, 0]
        w = A - L[k]
        with np.errstate(divide="ignore", invalid="ignore"):
            t = (w[:, 0] * D[:, 1] - w[:, 1] * D[:, 0]) / den
            s = (w[:, 0] * d[1] - w[:, 1] * d[0]) / den
        for i in np.nonzero((den != 0.0) & (t >= 0.0) & (t <= 1.0) & (s >= -1e-12) & (s <= 1.0 + 1e-12))[0]:
            cuts.append((k + float(t[i]), on_edge(int(i), float(np.clip(s[i], 0.0, 1.0)))))
    cuts.sort(key=lambda c: c[0])
    marks = [(0.0, L[0]), *cuts, (last, L[-1])]
    parts = []
    for (a, p), (b, q) in zip(marks, marks[1:]):
        if b - a < 1e-9:
            continue
        mid = [place(a + x * (b - a)) for x in (0.5, 0.31, 0.77)]
        # a line along the trim's or the surface's own edge counts as inside: looked at from a hair to each side
        t = place(b) - place(a)
        side = np.array([-t[1], t[0]]) / max(float(np.linalg.norm(t)), 1e-300) * 1e-7 * size
        if not any(inside(loops, [m + x * side for m in mid]).all() for x in (0.0, 1.0, -1.0)):
            continue
        inner = [tuple(L[k]) for k in range(int(math.floor(a)) + 1, int(math.ceil(b))) if a + 1e-9 < k < b - 1e-9]
        piece = [tuple(p), *inner, tuple(q)]
        if parts and parts[-1][1] == a:                 # (a cut that only touches the edge)
            parts[-1] = (parts[-1][0], b, parts[-1][2] + piece[1:])
        else:
            parts.append((a, b, piece))
    if closed and len(parts) > 1 and parts[0][0] == 0.0 and parts[-1][1] == last:
        a, b = parts.pop(), parts.pop(0)
        parts.append((a[0], b[1], a[2] + b[2][1:]))     # a ring that begins inside the trim
    return [[tuple(map(float, x)) for x in p] for _a, _b, p in parts]


def trace(S, loops, spec, mm):
    """The lines of `spec` on the world-space surface S inside the trim: [(points, (u, v) points, number of the light)]."""
    size = float(np.ptp(np.asarray(S[6], dtype=np.float64), axis=0).max())
    fast = spec.get("visual")                           # Visual: polylines within this of the line (0.3 traced, 0.6 thinned)
    tol = min(TOL_MM / mm, 0.3 * fast) if fast else TOL_MM / mm
    out = []
    for how, no in conditions(S, spec, mm):
        lines = contour_uv(S, how["field"], tol, spec.get("depth", 6), **{k: v for k, v in how.items() if k != "field"})
        for line in border_lines(S, how, lines):
            if len(line) < 2:
                continue
            for uv in clip_line(line, loops, value_of(S, how), ends(S)):
                P = np.asarray(_sc().surface_eval(S, uv)[0], dtype=np.float64)
                step = np.linalg.norm(np.diff(P, axis=0), axis=1)
                if step.sum() < max(2.0 * tol, 1e-6 * size):
                    continue                            # of no length (a pole)
                keep = np.concatenate([step > 1e-9 * size, [True]])     # (a point on the next one goes, the last stays)
                if fast:
                    keep[keep] = _needed(P[keep], 0.6 * fast)
                out.append((P[keep], [q for q, k in zip(uv, keep) if k], no))
    return out


# --------------------------------------------------------------------------- curves and their history

def _thin(P):
    """Enough points for the 3D curve."""
    step = max(1, len(P) // 400)
    return [tuple(map(float, p)) for p in [*P[:-1:step], P[-1]]]


def _needed(P, tol):
    """Which points a polyline needs to stay within tol of itself (its ends always)."""
    from .xsections import thin
    kept = {tuple(q) for q in thin(P, tol).tolist()}
    return np.array([tuple(q) in kept for q in P.tolist()])


def _visual(context, name, P, uv, so):
    """A polyline of Visual beside the surface so: a mesh of edges, no curve."""
    ob = bpy.data.objects.new(name, bpy.data.meshes.new(name))
    for c in so.users_collection or [context.collection]:
        c.objects.link(ob)
    ob.show_in_front = True
    _write_visual(ob, so, P, uv)
    return ob


def _write_visual(ob, so, P, uv):
    from mathutils import Matrix
    ob.matrix_world = Matrix.Translation(tuple(map(float, P[0])))
    ob.data.clear_geometry()
    ob.data.from_pydata([tuple(map(float, q)) for q in P - P[0]], [(i, i + 1) for i in range(len(P) - 1)], [])
    ob.data.update()
    ob[VISUAL] = json.dumps({"surface": so.name, "uv": [list(q) for q in uv]})


def _loops(ob):
    from .importing import TRIM_KEY
    return json.loads(ob[TRIM_KEY])["loops"] if TRIM_KEY in ob else None


def _signature(S, spec):
    from .surfedit import _shape_key
    return _shape_key(S) + json.dumps({k: v for k, v in spec.items() if k not in ("piece", "of", "dom")}, sort_keys=True)


def make(context, ob, spec, history=True, loops=None):
    """The curves of `spec` on the surface ob; loops: the trim to use instead of the surface's own."""
    from .surfedit import _make_cos, sworld
    from .surftools import BUILD_KEY
    from .units import mm_per_unit
    from .visual import opposite
    S = sworld(ob)
    loops = _loops(ob) if loops is None else loops
    spec = {"tool": "SURFEVAL", "curves": [], "surfaces": [ob.name], "part": ob.name, **spec, "loops": loops or None,
            "dom": [list(d) for d in ends(S)]}
    if spec["kind"] == "CURVATURE":
        spec["opposite"] = opposite(ob)
    got = trace(S, loops, spec, mm_per_unit(context.scene))
    made = []
    for i, (P, uv, _no) in enumerate(got):
        name = f"{ob.name} {spec['kind'].lower()}"
        c = _visual(context, name, P, uv, ob) if spec.get("visual") else _make_cos(context, name, _thin(P), uv, ob, line=True)
        if history:
            c[BUILD_KEY] = json.dumps({**spec, "piece": i, "of": len(got)})
            c[SIG] = _signature(S, spec)
        made.append(c)
    return made


def _apart(a, b):
    """How far two (u, v) lines are apart: from the points of the first to those of the second."""
    a, b = np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)
    a = a[np.linspace(0, len(a) - 1, min(len(a), 33)).astype(int)]
    return float(np.sqrt(((a[:, None] - b[None]) ** 2).sum(2)).min(1).max())


def _write(ob, so, P, uv):
    if VISUAL in ob:
        _write_visual(ob, so, P, uv)
        return
    from .curveedit import replace_curve
    from .surfedit import COS_KEY, cos_fit, straight
    tol = max(float(getattr(bpy.context.scene, "surfcore_tol_position", 1e-5)), 1e-9)
    P = _thin(P)
    replace_curve(ob, straight(P, 1e-3 * tol) or cos_fit(P, tol))
    ob[COS_KEY] = json.dumps({"surface": so.name, "uv": [list(p) for p in uv]})


def _show(ob, on):
    from . import display_child
    from .switches import set_hidden
    for o in (ob, display_child(ob)):
        if o is not None:
            try:
                set_hidden(o, not on)
            except RuntimeError:                        # (not in this view layer)
                pass


def update(ob, spec):
    """History: the curves of this run on the surface traced again. The first one that is rebuilt does it for all."""
    from .history import TOOL_KEY, family
    from .surfedit import COS_KEY, _make_cos, sworld
    from .surftools import BUILD_KEY
    from .units import mm_per_unit
    from .visual import opposite
    so = bpy.data.objects.get(spec["surfaces"][0])
    if so is None or "sc_surface" not in so:
        raise ValueError("the surface is missing")
    S = sworld(so)
    dom = [list(d) for d in ends(S)]
    if not np.allclose(dom, spec["dom"], rtol=0.0, atol=1e-9):      # extended, rebuilt: the trim of now
        spec = {**spec, "dom": dom, "loops": _loops(so)}
    if spec["kind"] == "CURVATURE":
        spec = {**spec, "opposite": opposite(so)}
    sig = _signature(S, spec)
    if ob.get(SIG) == sig:
        return
    mates = []
    for o in family(ob):
        s = json.loads(o[BUILD_KEY]) if BUILD_KEY in o else {}
        if o != ob and s.get("tool") == "SURFEVAL" and all(s.get(k) == v for k, v in spec.items()
                                                           if k not in ("piece", "dom", "loops", "opposite")):
            mates.append(o)
    mates.append(ob)
    got = trace(S, spec.get("loops"), spec, mm_per_unit(bpy.context.scene))
    uvs = {o.name: json.loads(o[VISUAL if VISUAL in o else COS_KEY])["uv"] for o in mates}
    near = sorted((_apart(uvs[o.name], g[1]) + _apart(g[1], uvs[o.name]), o.name, i) for o in mates for i, g in enumerate(got))
    to, used = {}, set()
    for _d, n, i in near:
        if n not in to and i not in used:
            to[n] = i
            used.add(i)
    for o in mates:
        i = to.get(o.name)
        o[SIG] = sig
        if i is None:                                   # the surface has no such line now
            o[HIDDEN] = True
            _show(o, False)
            o[BUILD_KEY] = json.dumps({**spec, "piece": json.loads(o[BUILD_KEY]).get("piece", 0), "of": len(got)})
            continue
        if HIDDEN in o:
            del o[HIDDEN]
            _show(o, True)
        _write(o, so, *got[i][:2])
        o[BUILD_KEY] = json.dumps({**spec, "piece": i, "of": len(got)})
    new = [i for i in range(len(got)) if i not in used][:max(0, len(got) - spec["of"])]     # (not those the user deleted)
    for i in new:
        c = _visual(bpy.context, ob.name, *got[i][:2], so) if spec.get("visual") else \
            _make_cos(bpy.context, ob.name, _thin(got[i][0]), got[i][1], so, line=True)
        c[BUILD_KEY], c[SIG] = json.dumps({**spec, "piece": i, "of": len(got)}), sig
        if TOOL_KEY in ob:
            c[TOOL_KEY] = json.dumps({**json.loads(ob[TOOL_KEY]), "i": 1 + max(json.loads(o[TOOL_KEY])["i"] for o in family(ob))})


# --------------------------------------------------------------------------- the tools

TYPES = [("ROTATION", "Rotation", "The direction as rotations about X, Y and Z"), ("VECTOR", "Vector", "The direction as a vector")]


def _history_prop():
    return BoolProperty(name="Create History", default=True, description="The curves follow when the surface changes (Alias: on)")


def _depth_prop():
    return IntProperty(name="Subdivisions", default=6, min=1, max=6, description="Quality of the lines: low for drafts, high for final results (Alias: 6)")


def _placed():
    return BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'})


def _vector(name, text):
    return FloatVectorProperty(name=name, size=3, default=(0.0, 0.0, 1.0), description=text)


def _rotation():
    return FloatVectorProperty(name="Rotation", size=3, default=(0.0, 0.0, 0.0), subtype='EULER', description="About X, Y and Z")


def _point(name, text, default=(0.0, 0.0, 0.0)):
    return FloatVectorProperty(name=name, size=3, default=default, subtype='TRANSLATION', unit='LENGTH', description=text)


def _auto_update_prop():
    return BoolProperty(name="Auto Update", default=True,
                        description="Update the curves-on-surface as you change the values in the window (Alias: on); off: with Update")


def _update_prop():
    return BoolProperty(name="Update", default=False, options={'SKIP_SAVE'},
                        description="Update the curves on surface to correspond to the current options (with Auto Update off)")


def _undo_all_prop():
    return BoolProperty(name="Undo All", default=False, options={'SKIP_SAVE'},
                        description="Undo all the changes made by the tool and return to the original surface")


def _name_prop(label, what):
    return StringProperty(name=label, default="", options={'SKIP_SAVE'}, description=f"The name of a {what} to position / align the tool with it")


def _hidden_text():
    return StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})


def _plain(v):
    """An option's value for JSON."""
    return [float(x) for x in v] if hasattr(v, "__len__") and not isinstance(v, str) else v


def _controls(op, layout, tool):
    """Alias' Control Options and buttons, the same in all four."""
    row = layout.row()
    row.prop(op, "auto_update")
    if not op.auto_update:
        row.prop(op, "update", toggle=True)
    layout.prop(op, "history")
    row = layout.row()
    if not op.sc_reopen:                                # (opened by Query Edit: Ctrl+Z)
        row.prop(op, "undo_all", toggle=True)
    row.operator("surfcore.surface_evaluate_next").tool = tool


class _Evaluate:
    """A tool that draws curves on the picked surfaces."""
    bl_options = {'REGISTER', 'UNDO'}
    sc_place = {}               # the options a picked point, vector or plane fills in: {"at": option, "along": option}
    SETS = ("sc_placed", "direction_type", "sc_named", "sc_applied", "update", "undo_all")     # options of the subclasses, set here on purpose
    OPTIONS = ()                # what waits for Update while Auto Update is off

    def _construction(self, context, surfs=()):
        """Alias: the manipulator starts at the centre of the picked surfaces' CV box (Alias 2027.1); a point, vector or
        plane picked with the surfaces puts it there. Only on the first run, and not where the caller set the option."""
        if self.sc_placed:
            return
        self.sc_placed = True
        at = self.sc_place.get("at")
        from .units import filled
        if at and surfs and (filled(self, at) or not self.properties.is_property_set(at)):
            from .surfedit import sworld
            P = np.concatenate([np.asarray(sworld(o)[6], dtype=np.float64).reshape(-1, 3) for o in surfs])
            setattr(self, at, tuple(0.5 * (P.min(axis=0) + P.max(axis=0))))
        for o in context.selected_objects:
            if o.get("sc_construction") not in ("POINT", "VECTOR", "PLANE"):
                continue
            at, along = self.sc_place.get("at"), self.sc_place.get("along")
            if at:
                setattr(self, at, tuple(o.matrix_world.translation))
            if along and o["sc_construction"] != "POINT":
                setattr(self, along, tuple(o.matrix_world.to_3x3().col[2].normalized()))
                self.direction_type = "VECTOR"

    def _named(self, context):
        """Vector/Plane/Point: the construction object named there places the tool, once, when the name is entered. A name
        that cannot is reported and changes nothing."""
        name = getattr(self, "place_by", "")
        if name == getattr(self, "sc_named", ""):
            return
        self.sc_named = name
        ob = context.scene.objects.get(name) if name else None
        kind = ob.get("sc_construction") if ob is not None else None
        at, along = self._takes()
        if not name:
            return
        if kind not in (("POINT", "VECTOR", "PLANE") if at and along else ("POINT",) if at else ("VECTOR", "PLANE")):
            self.report({'WARNING'}, f"{self.bl_label}: {name} is no construction " + ("point, vector or plane" if at and along else "point" if at else "vector"))
            return
        if at:
            setattr(self, at, tuple(ob.matrix_world.translation))
        if along and kind != "POINT":
            setattr(self, along, tuple(ob.matrix_world.to_3x3().col[2].normalized()))
            self.direction_type = "VECTOR"

    def _takes(self):
        """(the option a named object's place goes into, the one its direction goes into), either may be None."""
        return self.sc_place.get("at"), self.sc_place.get("along")

    def execute(self, context):
        """Auto Update off: changed options wait for Update. Undo All: this run builds nothing (the undo before it took the curves
        away)."""
        now, hold = {n: _plain(getattr(self, n)) for n in self.OPTIONS}, None
        undo, self.undo_all = self.undo_all and not self.sc_reopen, False
        if undo:
            self.sc_applied, self.update = json.dumps({"undone": True}), False
            self.report({'INFO'}, f"{self.bl_label}: all undone")
            return {'FINISHED'}
        if not self.auto_update and not self.update and self.sc_applied:
            hold = json.loads(self.sc_applied)
            if hold.get("undone"):
                self.report({'INFO'}, f"{self.bl_label}: press Update to create the curves (Auto Update off)")
                return {'FINISHED'}
            for n, v in hold.items():
                if n in now:
                    setattr(self, n, v)
        try:
            res = self._execute(context)
        finally:
            if hold:
                for n, v in now.items():
                    setattr(self, n, v)
        if not hold:
            self.sc_applied = json.dumps({n: _plain(getattr(self, n)) for n in self.OPTIONS})
        self.update = False
        if hold and hold != now:
            self.report({'INFO'}, f"{self.bl_label}: options changed; press Update to apply them (Auto Update off)")
        return res

    def _frame(self, vector, rotation):
        """The manipulator's frame (columns X, Y, Z): Z the direction."""
        from .construct import _frame
        M = Euler(rotation).to_matrix() if self.direction_type == "ROTATION" else _frame(_unit(vector))
        return np.array(M, dtype=np.float64)

    def _execute(self, context):
        from .surfedit import _select, picked_surfaces
        from .surftools import BUILD_KEY
        surfs = picked_surfaces(context)
        if not surfs:
            self.report({'INFO'}, f"{self.bl_label}: pick the surfaces")
            return {'CANCELLED'}
        self._construction(context, surfs)
        self._named(context)
        trims = {}                                      # opened again: the trims from when the curves were made
        if getattr(self, "sc_reopen", ""):
            from .history import family
            for o in family(bpy.data.objects[json.loads(self.sc_reopen)["ob"]]):
                s = json.loads(o.get(BUILD_KEY, "{}"))
                if s.get("tool") == "SURFEVAL":
                    trims[s["part"]] = s["loops"] or []
        made, none = [], []
        try:
            spec = self._spec()
            for ob in surfs:
                got = make(context, ob, spec, self.history, trims.get(ob.name))
                made += got
                none += [] if got else [ob.name]
        except ValueError as e:
            self.report({'WARNING'}, f"{self.bl_label}: {e}")
            return {'CANCELLED'}
        if not made:
            self.report({'INFO'}, f"{self.bl_label}: no line on the picked surface(s)")
            # as Alias 2027.1 the options stay, another value looks at the same surfaces again (opened again: the curves stay as they are)
            return {'CANCELLED'} if getattr(self, "sc_reopen", "") else {'FINISHED'}
        _select(context, made)
        self.report({'INFO'}, f"{self.bl_label}: {len(made)} " + ("visual curve(s)" if spec.get("visual") else "curve(s) on surface") + (f"; none on {', '.join(none)}" if none else ""))
        return {'FINISHED'}


class SURFCORE_OT_contour(_Evaluate, bpy.types.Operator):
    """Contour (Alias: Surface Evaluate): curves on surface from a single plane cross-section. A construction point, vector or
    plane picked with the surfaces places the plane"""
    bl_idname = "surfcore.contour"
    bl_label = "Contour"
    OPTIONS = ("origin", "direction_type", "normal", "rotation", "place_by", "history")
    sc_length_vectors = ("origin",)
    sc_place = {"at": "origin", "along": "normal"}
    origin: _point("Plane Origin", "The point the cutting plane passes through")
    direction_type: EnumProperty(name="Direction Type", items=TYPES, default="VECTOR")
    normal: _vector("Plane Normal", "The vector perpendicular to the plane")
    rotation: _rotation()
    place_by: _name_prop("Vector/Plane/Point", "point, vector or plane")
    sc_named: _hidden_text()
    auto_update: _auto_update_prop()
    update: _update_prop()
    undo_all: _undo_all_prop()
    sc_applied: _hidden_text()
    history: _history_prop()
    sc_placed: _placed()

    def draw(self, context):
        L = self.layout
        L.column().prop(self, "origin")
        L.row().prop(self, "direction_type", expand=True)
        L.column().prop(self, "rotation" if self.direction_type == "ROTATION" else "normal")
        L.prop_search(self, "place_by", context.scene, "objects")
        _controls(self, L, "surfcore.contour")

    def _spec(self):
        return {"kind": "CONTOUR", "origin": list(self.origin), "normal": [float(x) for x in self._frame(self.normal, self.rotation)[:, 2]]}


class SURFCORE_OT_horizon(_Evaluate, bpy.types.Operator):
    """Horizon (Alias: Surface Evaluate): curves on surface along the horizon line, seen from a point or a direction. A
    construction point (Perspective) or vector (Orthogonal) picked with the surfaces sets it"""
    bl_idname = "surfcore.horizon"
    bl_label = "Horizon"
    OPTIONS = ("horizon_type", "point", "direction_type", "direction", "rotation", "place_by", "history")
    sc_length_vectors = ("point",)
    sc_place = {"at": "point", "along": "direction"}
    horizon_type: EnumProperty(name="Horizon Type", default="PERSPECTIVE", items=[
        ("PERSPECTIVE", "Perspective", "Seen from a point in space (Alias' default)"),
        ("ORTHOGONAL", "Orthogonal", "Seen along a direction, the viewpoint at infinity")])
    point: _point("View Point", "The point from which the surfaces and the horizon are seen")
    direction_type: EnumProperty(name="Direction Type", items=TYPES, default="VECTOR")
    direction: _vector("View Direction", "The direction along which the surfaces and the horizon are seen")
    rotation: _rotation()
    place_by: _name_prop("Point / Vector", "point (Perspective) or vector (Orthogonal)")
    sc_named: _hidden_text()
    auto_update: _auto_update_prop()
    update: _update_prop()
    undo_all: _undo_all_prop()
    sc_applied: _hidden_text()
    history: _history_prop()
    sc_placed: _placed()

    def draw(self, context):
        L = self.layout
        L.row().prop(self, "horizon_type", expand=True)
        if self.horizon_type == "PERSPECTIVE":
            L.column().prop(self, "point")
        else:
            L.row().prop(self, "direction_type", expand=True)
            L.column().prop(self, "rotation" if self.direction_type == "ROTATION" else "direction")
        L.prop_search(self, "place_by", context.scene, "objects", text="Point" if self.horizon_type == "PERSPECTIVE" else "Vector")
        _controls(self, L, "surfcore.horizon")

    def _takes(self):
        return ("point", None) if self.horizon_type == "PERSPECTIVE" else (None, "direction")

    def _spec(self):
        if self.horizon_type == "PERSPECTIVE":
            return {"kind": "HORIZON", "type": "PERSPECTIVE", "point": list(self.point)}
        return {"kind": "HORIZON", "type": "ORTHOGONAL", "direction": [float(x) for x in self._frame(self.direction, self.rotation)[:, 2]]}


class SURFCORE_OT_highlights(_Evaluate, bpy.types.Operator):
    """Highlights (Alias: Surface Evaluate): curves on surface along the highlight lines of one or more parallel lights. A
    construction point, vector or plane picked with the surfaces places the light"""
    bl_idname = "surfcore.highlights"
    bl_label = "Highlights"
    OPTIONS = ("origin", "direction_type", "direction", "rotation", "count", "width", "spacing", "place_by", "depth", "visual", "tolerance", "history")
    sc_length_vectors = ("origin",)
    sc_place = {"at": "origin", "along": "direction"}
    origin: _point("Light Origin", "A point of the first light (starts at the centre of the picked surfaces' CV box)", (0.0, 0.0, 0.1))
    direction_type: EnumProperty(name="Direction Type", items=TYPES, default="VECTOR")
    direction: _vector("Light Direction", "The direction of the lights (lines along it); more lights lie beside the first along -X of its frame")
    rotation: _rotation()
    count: IntProperty(name="Number of Lights", default=1, min=1, max=100, description="Alias: 1")
    width: FloatProperty(name="Light Width", default=0.0, min=0.0, unit='LENGTH', precision=3,
                         description="0: one curve; more: two curves, the edges of a wide highlight (one light only)")
    spacing: FloatProperty(name="Light Spacing", default=0.1, min=1e-6, unit='LENGTH', precision=3, description="Between the lights (Alias: 100 mm)")
    depth: _depth_prop()
    place_by: _name_prop("Vector/Plane/Point", "point, vector or plane")
    sc_named: _hidden_text()
    visual: BoolProperty(name="Visual", default=False, description="Draw fast polylines instead of curves-on-surface. They can be picked, for "
                         "example to delete them, but not used to create geometry. Alias: off")
    tolerance: FloatProperty(name="Display Tolerance", default=0.0001, min=1e-7, unit='LENGTH', precision=4,
                             description="The quality of the visual curves (Alias: 0.1 mm)")
    auto_update: _auto_update_prop()
    update: _update_prop()
    undo_all: _undo_all_prop()
    sc_applied: _hidden_text()
    history: _history_prop()
    sc_placed: _placed()

    def draw(self, context):
        L = self.layout
        L.column().prop(self, "origin")
        L.row().prop(self, "direction_type", expand=True)
        L.column().prop(self, "rotation" if self.direction_type == "ROTATION" else "direction")
        L.prop(self, "count")
        L.prop(self, "width" if self.count == 1 else "spacing")
        L.prop_search(self, "place_by", context.scene, "objects")
        L.prop(self, "visual")
        L.prop(self, "depth")
        row = L.row()
        row.enabled = self.visual
        row.prop(self, "tolerance")
        _controls(self, L, "surfcore.highlights")

    def _spec(self):
        F = self._frame(self.direction, self.rotation)
        if self.direction_type != "ROTATION":
            F = _least_turn(F[:, 2])
        # Alias 2027.1: the light along its direction, more lights along -X (histories before 2026-12-21: X / Y)
        return {"kind": "HIGHLIGHTS", "origin": list(self.origin), "along": [float(x) for x in F[:, 2]], "beside": [float(-x) for x in F[:, 0]],
                "count": self.count, "width": self.width, "spacing": self.spacing, "depth": self.depth,
                **({"visual": self.tolerance} if self.visual else {})}


class SURFCORE_OT_curvature_curves(_Evaluate, bpy.types.Operator):
    """Curvature (Alias: Surface Evaluate): curves on surface along lines of constant curvature"""
    bl_idname = "surfcore.curvature_curves"
    bl_label = "Curvature"
    OPTIONS = ("curvature_type", "value", "depth", "history")
    curvature_type: EnumProperty(name="Curvature Type", default="GAUSS", items=[
        ("PMAX", "Principal max", "The principal curvature that is larger in size, with its sign"),
        ("PMIN", "Principal min", "The principal curvature that is smaller in size, with its sign"),
        ("GAUSS", "Gaussian", "The product of the two principal curvatures"), ("MEAN", "Mean", "The average of the two principal curvatures")])
    value: FloatProperty(name="Curvature Value", default=0.0, precision=6, step=0.01,
                         description="1/mm (Gaussian: 1/mm²), positive where the surface bends towards its normal; 0: along the inflection lines. "
                         "Alias takes it per cm: its -0.09 is -0.009 here, its Gaussian 0.005 is 0.00005")
    depth: _depth_prop()
    auto_update: _auto_update_prop()
    update: _update_prop()
    undo_all: _undo_all_prop()
    sc_applied: _hidden_text()
    history: _history_prop()

    def draw(self, context):
        L = self.layout
        for p in ("curvature_type", "value", "depth"):
            L.prop(self, p)
        _controls(self, L, "surfcore.curvature_curves")

    def _construction(self, context, surfs=()):
        pass

    def _spec(self):
        return {"kind": "CURVATURE", "type": self.curvature_type, "value": self.value, "depth": self.depth}


class SURFCORE_OT_surface_evaluate_next(bpy.types.Operator):
    """Next (Alias: Surface Evaluate): finish creating curves-on-surface on the current surface and prompt for a new surface to evaluate"""
    bl_idname = "surfcore.surface_evaluate_next"
    bl_label = "Next"
    bl_options = {'INTERNAL'}
    tool: StringProperty(options={'SKIP_SAVE'})

    def execute(self, context):
        if self.tool not in {c.bl_idname for c in CLASSES}:
            return {'CANCELLED'}
        from . import sync_display_selection
        for o in context.selected_objects:
            o.select_set(False)
        context.view_layer.objects.active = None
        sync_display_selection(context.view_layer)
        name = self.tool
        bpy.app.timers.register(lambda: _start(name), first_interval=0.01)       # (after the options window's own button)
        return {'FINISHED'}


def _start(idname):
    """The tool from a timer in the main window's 3D view: nothing is picked, so it waits for the new surfaces."""
    from .history import _view_override
    over = _view_override(bpy.context)
    if over is not None:
        with over:
            try:
                getattr(bpy.ops.surfcore, idname.split(".")[1])('INVOKE_DEFAULT', True)
            except RuntimeError as e:
                print("surfcore: Next:", str(e).strip().splitlines()[-1])
    return None


CLASSES = (SURFCORE_OT_highlights, SURFCORE_OT_curvature_curves, SURFCORE_OT_contour, SURFCORE_OT_horizon)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))
    bpy.utils.register_class(SURFCORE_OT_surface_evaluate_next)


def unregister():
    bpy.utils.unregister_class(SURFCORE_OT_surface_evaluate_next)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
