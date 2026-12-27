# SPDX-License-Identifier: GPL-3.0-or-later
"""Fit Scan with several surfaces picked: the operator's part and the history of the net (maths: fitnet.py). One surface: meshfit.py, as Alias.

Every surface that was fitted holds the run's spec (sc_build, tool FITSCAN, rule NET) with its number `piece`; the net is solved once for all of them.
"""
import hashlib
import json

import bpy
import numpy as np

from . import fitnet

JOINTS = [("POSITION", "G0 Position", "Common edges stay together"),
          ("TANGENT", "G1 Tangent", "Neighbours are tangent along common edges"),
          ("CURVATURE", "G2 Curvature", "Neighbours have the same curvature along common edges")]
MOST_POINTS = 50000                             # of the scan for a whole net
_done = {}                                      # the last net solved: {what went in: (Net, results)}


def scan_points(meshes, most):
    """(points in world space, number of their mesh) of the scans, `most` at the utmost: vertices; where these are fewer, places on the faces too."""
    clouds = []
    for m in meshes:
        W = np.array(m.matrix_world)
        V = np.empty(3 * len(m.data.vertices), np.float32)
        m.data.vertices.foreach_get("co", V)
        V = V.reshape(-1, 3).astype(np.float64) @ W[:3, :3].T + W[:3, 3]
        T = np.empty(0, np.int32)
        if len(m.data.polygons):
            T = np.empty(3 * len(m.data.loop_triangles), np.int32)
            m.data.loop_triangles.foreach_get("vertices", T)
        clouds.append((V, V[T.reshape(-1, 3)] if len(T) else None))
    size = [float(np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1).sum()) if t is not None else 0.0 for _v, t in clouds]
    P, own = [], []
    for k, (V, t) in enumerate(clouds):
        share = max(200, int(most * (size[k] / sum(size) if all(size) else len(V) / max(sum(len(v) for v, _t in clouds), 1))))
        if len(V) > share:
            V = V[np.linspace(0, len(V) - 1, share).astype(int)]
        elif t is not None and size[k] > 0.0:   # large triangles: even places on them
            n = share - len(V)
            c = np.cumsum(np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1))
            i = np.minimum(np.searchsorted(c, (np.arange(n) + 0.5) / max(n, 1) * c[-1]), len(t) - 1)
            a, b = np.modf(np.arange(n) * 0.7548776662466927)[0], np.modf(np.arange(n) * 0.5698402909980532)[0]
            a, b = np.where(a + b > 1, 1 - a, a), np.where(a + b > 1, 1 - b, b)
            V = np.vstack([V, t[i, 0] + a[:, None] * (t[i, 1] - t[i, 0]) + b[:, None] * (t[i, 2] - t[i, 0])])
        P.append(V)
        own.append(np.full(len(V), k))
    return np.vstack(P), np.concatenate(own)


def solve(sc, surfs, names, meshes, o):
    """(Net, {number: (points, rms, largest distance)}) with the options o (the history's keys)."""
    fixed = [i for i, n in enumerate(names) if n in o["fixed"]]
    P, own = scan_points(meshes, min(o["max_points"] * max(len(surfs) - len(fixed), 1), max(o["max_points"], MOST_POINTS)))
    key = hashlib.sha256(json.dumps([[S[:6], S[6], S[7]] for S in surfs] + [{k: o[k] for k in sorted(o) if k not in ("piece", "surfaces", "meshes", "fixed")}, fixed]).encode()
                       + P.tobytes()).hexdigest()
    if key not in _done:
        S = [s if i in fixed or not o.get("structure") else sc.surface_rebuild(s, *o["structure"]) for i, s in enumerate(surfs)]
        net = fitnet.Net(sc, S, fixed, o["joint_distance"], [j[0] for j in JOINTS].index(o["continuity"]), names)
        out = net.fit(P, o.get("smoother", 1.0), o.get("keep_edges", False), o.get("direction"), o.get("proximity", 0.0), own)
        _done.clear()
        _done[key] = (net, out)
    return _done[key]


def build(spec, surfs):
    """Fit Scan's history for one surface of a net."""
    from . import sc
    meshes = [bpy.data.objects.get(n) for n in spec.get("meshes", [])]
    if any(m is None for m in meshes) or len(surfs) != len(spec["surfaces"]):
        raise ValueError("Fit Scan: an input is missing")
    try:
        net, out = solve(sc, surfs, spec["surfaces"], meshes, spec)
    except fitnet.Refused as e:
        raise ValueError(f"Fit Scan: {e}")
    n, rms, far = out[spec["piece"]]
    return net.surf(spec["piece"]), f"Fit Scan: {n} points, largest distance {far:.6g}"


def staying(op, names):
    """The names of the surfaces that stay as they are: ticked in the options, or given by a script in `fixed`."""
    try:
        v = json.loads(op.fixed) if op.fixed.startswith("[") else [op.fixed] if op.fixed else []
    except ValueError:
        v = [op.fixed]
    missing = [n for n in v if n not in names]
    if missing:
        raise fitnet.Refused(f"fixed: {', '.join(map(str, missing))} is not among the picked surfaces")
    return [n for i, n in enumerate(names) if n in v or i < len(op.stay) and op.stay[i]]


def draw(op, lay):
    """Fit Scan's options for several surfaces."""
    box = lay.box()
    box.label(text="Several surfaces")
    box.prop(op, "continuity")
    box.prop(op, "joint_distance")
    names = json.loads(op.net_names) if op.net_names else []
    if len(names) > 1:
        box.label(text="Stay as they are:")
        col = box.column(align=True)
        for i, n in enumerate(names[:len(op.stay)]):
            col.prop(op, "stay", index=i, text=n)


def run(op, context, surfs, meshes):
    """The operator with several surfaces."""
    from . import remember_selection, sc, surface_tuple
    from .meshfit import _store_fit
    from .surftools import BUILD_KEY
    from .units import mm_per_unit
    surfs = sorted(surfs, key=lambda o: o.name)
    names, mm = [o.name for o in surfs], mm_per_unit(context.scene)
    op.net_names = json.dumps(names)
    d = op._direction(context)
    try:
        spec = {"tool": "FITSCAN", "rule": "NET", "curves": [], "surfaces": names, "meshes": sorted(m.name for m in meshes), "fixed": staying(op, names),
                "continuity": op.continuity, "joint_distance": op.joint_distance, "direction": list(d) if d is not None else None, "proximity": op.proximity,
                "smoother": op.smoother, "keep_edges": op.keep_edges, "max_points": op.max_points,
                "structure": None if op.match_surface else [op.u_degree, op.v_degree, op.u_spans, op.v_spans]}
        net, res = solve(sc, [surface_tuple(o, world=True) for o in surfs], names, [bpy.data.objects[n] for n in spec["meshes"]], spec)
    except fitnet.Refused as e:
        op.report({'WARNING'}, f"Fit Scan: {str(e).format(*(c * mm for c in e.place)) if e.place else e}")
        return {'CANCELLED'}
    made = []
    for i in net.free:
        ob = _store_fit(context, surfs[i], net.surf(i), op.keep_originals, "_fit")
        made.append(ob)
        if ob is not surfs[i]:
            if op.create_metadata:
                ob[BUILD_KEY] = json.dumps({**spec, "piece": i})
            if not op.show_original:
                for o in [surfs[i]] + list(surfs[i].children):
                    o.hide_set(True)
    if op.deviation_check:
        from .diagnose import make_deviation
        for ob in made:
            for m in meshes:
                make_deviation(context, f"{ob.name}_deviation", {"tool": "MS", "inputs": [m.name, ob.name], "opts": {"min": False, "max": True, "mean": False, "comb": False}})
    for o in context.selected_objects:
        o.select_set(False)
    for o in made:
        o.select_set(True)
    context.view_layer.objects.active = made[-1]
    remember_selection(context.view_layer)
    s, joints, bad = context.scene, net.measure(), []
    for a, ea, b, eb, step, ang, cur in joints:
        over = [t for t, on in ((f"{step * mm:.3g} mm", step > s.surfcore_tol_position), (f"{ang:.3g} deg", net.cont > 0 and ang > s.surfcore_tol_angle),
                                (f"curvature {cur * 100:.3g} %", net.cont > 1 and cur > s.surfcore_tol_curv / 100.0)) if on]
        if over:
            bad.append(f"{names[a]} and {names[b]} do not meet: {', '.join(over)}")
    bad += [f"an edge of {names[p[0]]} lies on a part of an edge of {names[q[0]]}: not joined" for p, q in net.part]
    alone = [names[i] for i in net.free if not any(i in (j[0], j[2]) for j in net.J)]
    if alone:
        bad.append(f"no common edge with another surface within {op.joint_distance * mm:.3g} mm: {', '.join(alone[:4])}{' ...' if len(alone) > 4 else ''}")
    n = sum(r[0] for r in res.values())
    text = f"Fit Scan: {len(made)} surface{'' if len(made) == 1 else 's'}, {len(joints)} joint{'' if len(joints) == 1 else 's'} G{net.cont}, {n} points, " \
           f"rms {(sum(r[1] ** 2 * r[0] for r in res.values()) / max(n, 1)) ** 0.5 * mm:.4f} mm, largest distance {max(r[2] for r in res.values()) * mm:.4f} mm"
    op.report({'WARNING'} if bad else {'INFO'}, text + "".join("; " + b for b in bad[:3]) + (f"; {len(bad) - 3} more" if len(bad) > 3 else ""))
    return {'FINISHED'}
