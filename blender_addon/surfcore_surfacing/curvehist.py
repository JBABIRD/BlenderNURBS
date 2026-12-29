# SPDX-License-Identifier: GPL-3.0-or-later
"""Construction history of the curve tools that make several pieces in one run: Project ("PROJECT"), Intersect
("INTERSECT") and Iso Angle's curves ("ISOANGLE"), after Alias' Create History option (on by default:
tro_proj_create_trim_history, tro_isect_create_trim_history, mo_isoangle_history).

Every piece holds the run's spec (sc_build) with its number ("piece", "of"). When an input changes, the first piece that is
rebuilt computes all of them again and gives each old piece the new one nearest to it; a piece that has nothing left (the curve
now misses that part of the surface) is hidden and says so in its report, and comes back when it has a piece again. New
pieces beyond the run's first count get new curves. How Alias matches the pieces after such a change was not compared.

Project Tangent ("PROJTAN", mo_tanproj_create_history) changes the picked curve itself: its history sits on the curve, as
Align's does. When the surface (or the two crossing curves) changes, the end is projected again from the curve as it was
before the tool, so long as its CVs are those the tool made; CVs moved by hand since are the new start (Align's rule).
"""
import json

import bpy
import numpy as np

HIDDEN = "sc_hist_gone"     # a piece the inputs no longer give (hidden until they give it again)
SIG = "sc_hist_sig"         # the inputs and options the pieces were last computed for
GONE = "History: the inputs give no such piece any more"


def _sc():
    from . import sc
    return sc


def along(spec):
    """The spec with the picked construction vector's present direction (as in Alias 2027.1 a projection follows its vector, alias_check/ANSWERS_2027-12-28.md);
    without the vector the direction stays as it was."""
    if spec.get("picked_vector"):
        from .curveedit import picked_vector_axis
        try:
            return {**spec, "dir": list(picked_vector_axis(spec["picked_vector"]))}
        except ValueError:
            pass
    return spec


def write_spec(obs, spec):
    """Write one run's spec on its pieces (`obs`, in order)."""
    from .surftools import BUILD_KEY
    sig = _signature(spec)
    for i, o in enumerate(obs):
        o[BUILD_KEY] = json.dumps({**spec, "piece": i, "of": len(obs)})
        o[SIG] = sig


def _object(name, what):
    o = bpy.data.objects.get(name)
    if o is None:
        raise ValueError(f"the {what} {name!r} is missing")
    return o


def _key(*arrays):
    import hashlib
    h = hashlib.blake2b(digest_size=8)
    for a in arrays:
        h.update(np.asarray(a if a is not None else (), dtype=np.float64).tobytes())
    return h.hexdigest()


def _signature(spec):
    from .curveedit import world
    from .surfedit import sworld
    keys = []
    for n in spec.get("curves", []):
        c = world(_object(n, "curve"))
        keys.append(_key(c[1], c[2], c[3]))
    for n in spec.get("surfaces", []):
        S = sworld(_object(n, "surface"))
        keys.append(_key(S[6], S[2], S[3], S[7]))
    return json.dumps([keys, {k: v for k, v in spec.items() if k not in ("piece", "of")}], sort_keys=True)


def single_options(spec):
    """Project's Single Span for surfedit.project_pieces, with the scene's position tolerance; None when it is off."""
    one = spec.get("single")
    return one and {**one, "tol": max(float(getattr(bpy.context.scene, "surfcore_tol_position", 1e-5)), 1e-9)}


def pieces(spec):
    """The pieces the inputs give now: [(kind, ...)] as surfedit.project_pieces; Intersect: ("LINE", points, uv)."""
    from .curveedit import world
    from .surfedit import domain, intersection_curves, project_pieces, sworld
    if spec["tool"] == "ISOANGLE":
        from .isocurves import isoangle_pieces
        s = _object(spec["surfaces"][0], "surface")
        return isoangle_pieces(s, sworld(s), spec)
    if spec["tool"] == "PROJECT":
        c, s = _object(spec["curves"][0], "curve"), _object(spec["surfaces"][0], "surface")
        d = tuple(spec["dir"]) if spec.get("dir") else None
        return project_pieces(world(c), sworld(s), d, spec["create"], spec["curve_method"], spec["degree"], spec["spans"],
                              spec["samples"], single_options(spec), spec.get("fit_rule", ""), spec.get("fit_tol"))
    a, b = (_object(n, "surface") for n in spec["surfaces"])
    Sa, Sb = sworld(a), sworld(b)
    loops = spec.get("loops") or {}
    faces = [(m, loops[o.name], domain(S)) for m, o, S in ((1, a, Sa), (2, b, Sb)) if loops.get(o.name)]
    tol = max(float(getattr(bpy.context.scene, "surfcore_tol_position", 1e-5)), 1e-9)
    m = spec["part"][2]
    return [("LINE", pts, [p[m] for p in part]) for pts, part in intersection_curves(Sa, Sb, spec["steps"], tol, faces,
                                                                                        bool(spec.get("cut_start")), bool(spec.get("alias_dir")))[m - 1]]


def _surface_of(spec):
    if spec["tool"] in ("PROJECT", "ISOANGLE"):
        return spec["surfaces"][0]
    return spec["part"][spec["part"][2] - 1]


def _points(g):
    """Points along a piece, for matching."""
    if g[0] != "CURVE":
        P = np.asarray(g[1], dtype=np.float64)
        return P[np.linspace(0, len(P) - 1, min(len(P), 33)).astype(int)]
    crv = g[1]
    a, b = crv[1][crv[0]], crv[1][-crv[0] - 1]
    return np.array([_sc().curve_eval(crv, float(t), 0)[0] for t in np.linspace(a, b, 33)], dtype=np.float64)


def _apart(a, b):
    return float(np.sqrt(((a[:, None] - b[None]) ** 2).sum(2)).min(1).max())


def _show(ob, on):
    from . import display_child
    from .switches import set_hidden
    for o in (ob, display_child(ob)):
        if o is not None:
            try:
                set_hidden(o, not on)
            except RuntimeError:                        # (not in this view layer)
                pass


def _write(ob, g, so):
    from .curveedit import replace_curve
    from .surfedit import COS_KEY, cos_fit, straight
    if g[0] == "CURVE":
        replace_curve(ob, g[1])
        return
    tol = max(float(getattr(bpy.context.scene, "surfcore_tol_position", 1e-5)), 1e-9)
    P = [tuple(map(float, p)) for p in g[1]]
    replace_curve(ob, (g[3] if len(g) > 3 else None) or (straight(P, 1e-3 * tol) if g[0] == "LINE" else None) or cos_fit(P, tol))
    ob[COS_KEY] = json.dumps({"surface": so.name, "uv": [list(p) for p in g[2]]})


def _new(ob, g, so):
    from .curveedit import new_curve
    from .surfedit import _make_cos
    if g[0] == "CURVE":
        return new_curve(bpy.context, ob.name, g[1])
    c = _make_cos(bpy.context, ob.name, [tuple(map(float, p)) for p in g[1]], g[2], so, line=g[0] == "LINE", crv=g[3] if len(g) > 3 else None)
    if "sc_eval_curve" in ob:
        c["sc_eval_curve"] = ob["sc_eval_curve"]
    return c


def update(ob, spec):
    """History: the pieces of this run computed again. The first one that is rebuilt does it for all."""
    from . import REPORT_KEY
    from .curveedit import world
    from .history import TOOL_KEY, family
    from .surftools import BUILD_KEY
    base = {k: v for k, v in spec.items() if k not in ("piece", "of")}
    spec = along(spec)
    sig = _signature(spec)
    if ob.get(SIG) == sig:
        return
    so = _object(_surface_of(spec), "surface")
    mates = []
    for o in family(ob):
        s = json.loads(o[BUILD_KEY]) if BUILD_KEY in o else {}
        if o != ob and {k: v for k, v in s.items() if k not in ("piece", "of")} == base:
            mates.append(o)
    mates.append(ob)
    got = pieces(spec)
    pts = [_points(g) for g in got]
    old = {o.name: _points(("CURVE", world(o))) for o in mates}
    near = sorted((_apart(old[o.name], p) + _apart(p, old[o.name]), o.name, i) for o in mates for i, p in enumerate(pts))
    to, used = {}, set()
    for _d, n, i in near:
        if n not in to and i not in used:
            to[n] = i
            used.add(i)
    for o in mates:
        i = to.get(o.name)
        o[SIG] = sig
        if i is None:                                   # nothing left of this piece: reported, hidden
            o[HIDDEN] = True
            o[REPORT_KEY] = GONE
            _show(o, False)
            o[BUILD_KEY] = json.dumps({**spec, "piece": json.loads(o[BUILD_KEY]).get("piece", 0), "of": len(got)})
            continue
        if HIDDEN in o:
            del o[HIDDEN]
            _show(o, True)
        if str(o.get(REPORT_KEY, "")).startswith("History:"):
            del o[REPORT_KEY]
        _write(o, got[i], so)
        o[BUILD_KEY] = json.dumps({**spec, "piece": i, "of": len(got)})
    new = [i for i in range(len(got)) if i not in used][:max(0, len(got) - spec["of"])]     # (not those the user deleted)
    for i in new:
        c = _new(ob, got[i], so)
        c[BUILD_KEY], c[SIG] = json.dumps({**spec, "piece": i, "of": len(got)}), sig
        if TOOL_KEY in ob:
            c[TOOL_KEY] = json.dumps({**json.loads(ob[TOOL_KEY]), "i": 1 + max(json.loads(o[TOOL_KEY])["i"] for o in family(ob))})


# --------------------------------------------------------------------------- Project Tangent (the history on the curve itself)

TAN_KEY = "sc_tan_base"     # the curve's CVs before Project Tangent and those it made (local), for the next update
TAN_OPTS = ("control", "align", "reverse", "scale", "rotation", "tangent_angle", "keep_length")


def tangent_start(ob):
    """The curve Project Tangent starts from on its own result (world): as it was before the tool, while its CVs are those the
    tool made; after CVs were moved by hand, as it is now (as Align's history)."""
    from . import to_world
    from .curves import curve_tuple
    cur = curve_tuple(ob, world=False)
    try:
        b = json.loads(ob[TAN_KEY]) if TAN_KEY in ob else None
    except ValueError:
        b = None
    if b and len(b.get("made") or ()) == len(cur[2]) and len(b.get("before") or ()) == len(cur[2]) and b.get("knots") == list(cur[1]):
        P, M = np.asarray(cur[2], dtype=np.float64), np.asarray(b["made"], dtype=np.float64)
        if np.abs(P - M).max() <= 1e-6 * max(1e-9, float(np.ptp(P, axis=0).max())):
            return cur[0], cur[1], to_world(ob, b["before"]), cur[3]
    return curve_tuple(ob, world=True)


def tangent_made(ob, start):
    """After Project Tangent wrote `ob` from `start` (world): remember both for the next update."""
    from . import to_local
    from .curves import curve_tuple
    cur = curve_tuple(ob, world=False)
    ob[TAN_KEY] = json.dumps({"before": [list(map(float, q)) for q in to_local(ob, start[2])],
                              "made": [list(map(float, q)) for q in cur[2]], "knots": [float(x) for x in cur[1]]})


def tangent_plane(spec):
    """The surface (world tuple) the curve's end is made tangent to: the picked surface or the plane of the two curves."""
    from . import surface_tuple
    from .curveedit import crossing_plane, world
    if spec.get("crossing"):
        a, b = (_object(n, "curve") for n in spec["curves"])
        return crossing_plane(world(a), world(b))
    return surface_tuple(_object(spec["surfaces"][0], "surface"), world=True)


def update_tangent(ob, spec):
    """History of Project Tangent: the curve's end made tangent again, from the start (tangent_start)."""
    from . import REPORT_KEY
    from .curveedit import project_tangent, replace_curve
    from .curves import curve_tuple
    sig = json.dumps([_signature(spec), _key(curve_tuple(ob, world=False)[2], np.asarray(ob.matrix_world))])
    if ob.get(SIG) == sig:
        return
    start = tangent_start(ob)
    got = project_tangent(start, tangent_plane(spec), {k: spec[k] for k in TAN_OPTS}, bool(spec.get("crossing")))
    if got is None:                                     # the curve is left as it is, and says why
        ob[REPORT_KEY] = "History: the tangent lies along the surface normal, it has no direction in the tangent plane"
        return
    if str(ob.get(REPORT_KEY, "")).startswith("History:"):
        del ob[REPORT_KEY]
    replace_curve(ob, got[0])
    tangent_made(ob, start)
    ob[SIG] = json.dumps([_signature(spec), _key(curve_tuple(ob, world=False)[2], np.asarray(ob.matrix_world))])


def tangent_edited(ob, opts):
    """Project Tangent's handles in the view changed the curve (`opts`: Scale, Rotation, Tangent Angle ...): its history and the
    options Query Edit opens with take them over."""
    from .history import TOOL_KEY, _json
    from .surftools import BUILD_KEY
    spec = _json(ob, BUILD_KEY)
    if not spec or spec.get("tool") != "PROJTAN":
        return
    from .curves import curve_tuple
    b = _json(ob, TAN_KEY)
    if b:
        cur = curve_tuple(ob, world=False)
        ob[TAN_KEY] = json.dumps({**b, "made": [list(map(float, q)) for q in cur[2]], "knots": [float(x) for x in cur[1]]})
    ob[BUILD_KEY] = json.dumps({**spec, **{k: opts[k] for k in TAN_OPTS if k in opts}})
    rec = _json(ob, TOOL_KEY)
    if rec and isinstance(rec.get("options"), dict):
        rec["options"].update({k: opts[k] for k in TAN_OPTS if k in opts and k in rec["options"]})
        ob[TOOL_KEY] = json.dumps(rec)
    if SIG in ob:
        del ob[SIG]
