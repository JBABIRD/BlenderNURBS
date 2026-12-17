# SPDX-License-Identifier: GPL-3.0-or-later
"""Query Edit on objects of older files: the tool and its options read from the stored history (history.py, candidates).

Since v0.434.0 a tool writes itself down on what it builds (key sc_tool); before, the history (sc_build) held only what
the rebuild needs. What is read here is a guess that history.reopen tests: the tool has to come to the same history,
otherwise the next guess is tried, and after the last one the window with the history's own options opens."""
import math

TOOLS = {
    "ACCEL": "accelerated_surface", "ALIGN": "curve_align", "BALLCORNER": "ball_corner", "BRIDGEFILLET": "bridge_fillet",
    "COMBINE": "combine_surfaces", "CORNERBLEND": "corner_blend", "DRAFT": "draft", "EXTRUDE": "extrude", "EXTRUDEPATH": "extrude",
    "FILLET": "surface_fillet", "FILLETSET": "surface_fillet", "FILLETFLANGE": "fillet_flange", "FIT": "curve_fit",
    "FITSCAN": "fit_scan", "FLANGE": "flange", "GEOMAP": "geometry_mapping", "MESHCOLLAR": "mesh_collar",
    "MESHPROJCURVE": "mesh_project_curve", "MESHPROJNORMAL": "mesh_project_normal", "MIRROR": "mirror",
    "MULTIBLEND": "multi_blend", "MULTIBLEND3": "multi_blend", "OBJOFFSET": "object_offset", "OBJOFFSET_CURVE": "object_offset",
    "OFFSET": "surface_offset", "OFFSETWALL": "surface_offset", "OFFSET_CURVE": "curve_offset", "OFFSET_CHAIN": "curve_offset",
    "PANELGAP": "panel_gap", "PLANAR": "set_planar", "PROFILE": "profile", "PROFILETOUCH": "profile",
    "PROFILEBLEND": "profile_blend", "RAIL": "rail", "REFIT": "refit_surfaces", "REVOLVE": "revolve", "SKIN": "skin",
    "SQUARE": "square", "SRFMESH": "surface_from_mesh", "SYMFILLET": "symmetric_fillet",
    "SYMFILLETLINE": "symmetric_fillet_line", "TFLANGE": "tube_flange", "TRIM": "curve_trim", "TUBOFF": "tube",
    "TUBOFFCOS": "tube", "VAROFFSET": "variable_offset"}
AXES = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}


def _crown(sp):
    cr = sp.get("crown")
    if not cr:
        return {}
    return {"crown_mode": cr["mode"], "crown_proportional" if cr["mode"] == "PROPORTIONAL" else "crown_absolute": cr["value"],
            "crown_flip": cr["flip"], "crown_type": cr.get("type", "CENTRAL"), "crown_shape": cr.get("shape", 1.0),
            "crown_position": cr.get("position", 0.0)}


def _axis(v):
    """("X", 1.0) for a vector along a main axis, else (None, 0)."""
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    for k, a in AXES.items():
        d = sum(x * y for x, y in zip(v, a)) / n
        if abs(abs(d) - 1.0) < 1e-9:
            return k, d
    return None, 0.0


def _extrude(sp):
    if sp["tool"] == "EXTRUDEPATH":
        return [{"along": "PATH", "style": sp["style"]}]
    d = math.sqrt(sum(x * x for x in sp["vector"]))
    out = [{"direction": "NORMAL", "distance": x, "flip": f} for x in (0.0, d) for f in (False, True)]
    k, s = _axis(sp["vector"])
    return out + ([{"direction": k, "distance": d, "flip": s < 0}] if k else [])


def _revolve(sp):
    k, _s = _axis(sp["axis"])
    if k is None or sp.get("start"):
        return []
    o = {"axis": k, "sweep": sp["sweep"], "degree": sp["degree"], "spans": sp["spans"], "pitch": sp.get("pitch", 0.0)}
    if sp.get("periodic"):
        o.update(periodic=True, periodic_degree=sp["periodic"][0], periodic_spans=sp["periodic"][1])
    return [{**o, "axis_space": a} for a in ("LOCAL", "GLOBAL")]


def _multi_blend(sp):
    o = {"single_surface": sp["tool"] == "MULTIBLEND", "chain_select": sp.get("chain", True)}
    if sp["tool"] == "MULTIBLEND":
        return [{**o, "degree": sp["degree"], "tol": sp["tol"], "max_spans": sp["max_spans"],
                 "degree_v": sp.get("degree_v", 0), "edge_continuity": sp.get("continuity", "G1")}]
    o.update(split_type=sp.get("split", "PARAMETER"), seam_continuity="G2" if sp.get("seam_g2") else "G1",
             edge_continuity="G2" if sp.get("edge_g2") else "G1", inner_curvature=bool(sp.get("inner_g2")),
             cross_variation=bool(sp.get("cross_variation")), shape_factor=sp.get("shape", 1.0))
    sh = sp.get("star_shift") or [0.0, 0.0]
    if sp.get("star_height"):
        o.update(star_point="NORMAL", star_height=sp["star_height"])
    elif any(sh):
        o.update(star_point="VIEW" if sp.get("star_view") else "PLANAR", star_shift_a=sh[0], star_shift_b=sh[1])
        if sp.get("star_view"):
            o["sc_view"] = sp["star_view"]
    if sp.get("split_at"):
        o["split_at"] = (list(sp["split_at"]) + [0.5] * 8)[:8]
    return [o]


def _fillet(sp):
    o = {"trim": bool(sp.get("retrim"))}
    if sp["tool"] == "FILLETSET":
        import json
        o.update(set_a=json.dumps(sp["set_a"]), set_b=json.dumps(sp["set_b"]))
        return [o]
    if sp.get("end_radius"):                            # a variable fillet: the radii its manipulators set
        from .units import mm_per_unit
        o.update(variable=True, radius=sp["radius"], end_radius=sp["end_radius"], mid_radius=0.0,
                 radius_points=", ".join(f"{t!r} {r * mm_per_unit()!r}" for t, r in sp.get("mids") or []))
    return [{**o, "flip_a": a, "flip_b": b} for a, b in ((False, False), (True, False), (False, True), (True, True))] + [o]


def _profile(sp):
    import json
    return [{"manips": json.dumps(sp["manips"]) if sp.get("manips") else ""}]


def _sym_fillet(sp):
    r = "center_radius" if sp["section"] == "G1_TANGENT" else "radius"
    return [{r: sp["radius"], "plane": sp["plane"], "section": sp["section"], "form": sp["form"], "flip": f, "trim": t}
            for f in (False, True) for t in (False,)]


def _corner_blend(sp):
    return [{k: "TRIM" if sp.get(k, True) else "OFF" for k in ("base_trim", "blend_trim")}]


def _draft(sp):
    if sp.get("normal"):
        return [{"draft_type": "NORMAL", "flip": sp.get("side", 1.0) < 0}]
    o = {"flip": sp.get("side", 1.0) < 0, "angle_calc": "ROT" + sp.get("rot", "3D")}
    k, s = _axis(sp["pull"])
    return ([{**o, "pull": k}] if k and s > 0 else []) + [{**o, "pull": "VECTOR", "pull_vector": sp["pull"]}]


def _trim(sp):
    if sp.get("range"):
        return [{"trim_type": "RANGE", "range_start": sp["range"][0], "range_end": sp["range"][1]}]
    import bpy
    import json
    o = {"cutters": json.dumps(sp["cutters"]), "exact": sp.get("view") is None, "sc_view": sp.get("view") or (0.0, 0.0, 1.0)}
    src = bpy.data.objects.get(sp["source"])
    if src is None or sp.get("keep_param") is None:
        return [o]
    from .curveedit import _sc, world
    return [{**o, "where": {sp["source"]: list(_sc().curve_eval(world(src), float(sp["keep_param"]), 0)[0])}}]


def _curve_offset(sp):
    d = sp["distance"]
    o = {"distance": abs(d), "flip": d < 0}
    return [{**o, "both": b, "sc_view": sp.get("normal") or (0.0, 0.0, 1.0)} for b in (False, True)]


def _cos_offset(sp):
    if "measure" in sp:
        return [{"distance": sp["radius"], "flip": sp["side"] < 0, "both": b, "measure": sp["measure"]} for b in (False, True)]
    return [{"tangent_offset": sp.get("toff", 0.0), "normal_offset": sp.get("noff", 0.0)}]


def _surface_offset(sp):
    ex, d = sp.get("explicit") or [3, 3, 1, 1], sp["distance"]
    o = {"distance": abs(d), "flip": d < 0, "create_wall": sp["tool"] == "OFFSETWALL", "keep_continuity": bool(sp.get("keep")),
         "degree_type": "EXPLICIT" if ex[0] > 0 else "MIN", "spans_type": "EXPLICIT" if ex[2] > 0 else "MAX"}
    o.update({"u_degree": ex[0], "v_degree": ex[1]} if ex[0] > 0 else {"min_degree": -ex[0]})
    o.update({"u_spans": ex[2], "v_spans": ex[3]} if ex[2] > 0 else {"max_spans": -ex[2]})
    return [{**o, "both": b} for b in (False, True)]


def _combine(sp):
    if "opts" in sp:
        return [dict(sp["opts"])]
    ax = sp.get("axes")
    if not ax:
        return [{"automatic_direction": True}]
    return [{"automatic_direction": False, "direction_1": _axis(ax[0])[0], "direction_2": _axis(ax[1])[0]}]


def _from_mesh(sp):
    import json
    t = (list(sp.get("turn") or []) + [0.0] * 3)[:3]
    area = {"area_mode": "WHOLE"}
    if sp.get("faces") is not None:                     # [first, count, ...] of the picked triangles
        import bpy
        import numpy as np
        from .meshselect import pack
        mask = np.zeros(len(bpy.data.objects[sp["meshes"][0]].data.polygons), dtype=bool)
        for i, n in zip(sp["faces"][::2], sp["faces"][1::2]):
            mask[i:i + n] = True
        area = {"area_mode": "PICK", "target": sp["meshes"][0], "region_data": pack(mask)}
    return [{"creation_mode": sp["mode"], **area, "u_degree": sp["degrees"][0], "v_degree": sp["degrees"][1],
             "smooth": sp.get("smooth", 0.0) > 0, "smooth_factor": sp.get("smooth") or 0.2, "turn": t[0], "tilt_u": t[1],
             "tilt_v": t[2], "corners": json.dumps(sp["corners"]) if sp.get("corners") else ""}]


def _align(ln):
    mode = ln.get("mode", "EDGE")
    return [{"continuity": ln["level"], "tangent_scale": ln.get("tangent_scale", 1.0), "slave_edge": ln["slave_edge"],
             "master_edge": "AUTO" if mode in ("PROJECT", "COS") else ln["master_edge"],
             "alignment_type": "PROJECT" if mode == "PROJECT" else "EDGE", "vector": ln.get("vector", "VIEW"),
             "picked_vector": ln.get("picked_vector", ""), "explicit_control": not ln.get("refine_tol"), "no_cos": True,
             "sc_view": ln.get("dir") if ln.get("vector", "VIEW") == "VIEW" and ln.get("dir") else (0.0, 0.0, -1.0)}]


def _blend_surface(ln):
    return [{"continuity_a": ln["la"], "continuity_b": ln["lb"], "edge_a": ln["edge_a"], "edge_b": ln["edge_b"],
             "tangent_a": ln.get("ta", 1.0), "tangent_b": ln.get("tb", 1.0), **_crown(ln)}]


SPECIAL = {
    "EXTRUDE": _extrude, "EXTRUDEPATH": _extrude, "REVOLVE": _revolve, "MULTIBLEND": _multi_blend, "MULTIBLEND3": _multi_blend,
    "FILLET": _fillet, "FILLETSET": _fillet, "PROFILE": _profile, "PROFILETOUCH": _profile, "SYMFILLET": _sym_fillet,
    "SKIN": lambda sp: [{"multiple": len(sp["curves"]) < 3, **_crown(sp)}],
    "ALIGN": lambda sp: [{"continuity": sp["level"], "sc_ends": f'["{sp["slave_end"]}", "{sp["master_end"]}"]'}],
    "VAROFFSET": lambda sp: [dict(zip(("d00", "d10", "d01", "d11"), sp["corners"]))],
    "CORNERBLEND": _corner_blend, "DRAFT": _draft, "TRIM": _trim, "OFFSET_CURVE": _curve_offset, "OFFSET_CHAIN": _curve_offset,
    "TUBOFFCOS": _cos_offset, "OFFSET": _surface_offset, "OFFSETWALL": _surface_offset, "COMBINE": _combine,
    "SRFMESH": _from_mesh, "MESHPROJCURVE": lambda sp: [{"direction": "VIEW", "sc_view": [s * x for x in sp["dir"]]} for s in (-1.0, 1.0)],
    "FIT": lambda sp: [{"start": sp.get("range", [0.0, 1.0])[0], "end": sp.get("range", [0.0, 1.0])[1]}],
    "GEOMAP": lambda sp: [{"surface_u": "XYZ"[sp["iu"]], "surface_v": "XYZ"[sp["iv"]], "mapping_type": sp["type"],
                           "map_min_u": sp["min"][0], "map_min_v": sp["min"][1], "map_max_u": sp["max"][0],
                           "map_max_v": sp["max"][1]}],
}


def _edges(sp):
    """The surface edges among the inputs [(surface, edge)]."""
    out = []
    srf = sp.get("surfaces") or []
    for it in sp.get("inputs") or []:
        if it[0] == "E":
            out.append([it[1], it[2]])
    for it in sp.get("items") or []:
        if it[0] == "E":
            out.append([srf[it[1]], it[2]])
    if sp.get("edge") and srf and sp["tool"] != "OFFSETWALL":
        out.append([srf[0], sp["edge"]])
    return out


def from_history(ob, key, spec):
    """[(tool, options in metres, picked objects, picked edges, where they were clicked)] that may have built `ob` from its history `spec`."""
    from .units import to_metres
    if key == "sc_sblend":
        tool, guesses = "surfcore.blend_surface", _blend_surface(spec)
        obs, edges = [spec["a"], spec["b"]], []
    elif key is None and "master" in spec:              # Align: the link of a surface
        tool, guesses, edges = "surfcore.align", _align(spec), []
        obs = [ob.name, spec.get("cos") if spec.get("mode") == "COS" else spec["master"]]
    elif key == "sc_corner":
        tool, guesses, obs, edges = "surfcore.corner_fill", [{}], list(spec["blends"]), []
    else:
        name = spec.get("tool")
        if name not in TOOLS:
            return []
        tool = "surfcore." + ("combine_curves" if name == "COMBINE" and "sc_curve" in ob else TOOLS[name])
        if name == "TUBOFFCOS" and "measure" in spec:
            tool = "surfcore.curve_offset"
        edges = _edges(spec)
        own = {e[0] for e in edges}
        obs = list(spec.get("curves") or []) + [n for n in spec.get("surfaces") or [] if n not in own] + list(spec.get("meshes") or [])
        if name == "ALIGN":
            obs = [ob.name] + obs
        elif name == "TUBOFFCOS":                       # (the surface is the curve's own)
            obs = list(spec["curves"])
        try:
            guesses = SPECIAL[name](spec) if name in SPECIAL else [{}]
        except (KeyError, IndexError, TypeError):
            return []
    from .history import _cls, _props
    cls = _cls(tool)
    if cls is None:
        return []
    lengths, props = getattr(cls, "_sc_length_defaults", {}), _props(tool)
    plain = {k: v for k, v in spec.items() if k in props and k != "tool" and isinstance(v, (bool, int, float, str))}
    out = []
    for g in guesses:
        o = {"history": True, "create_history": True, "live": True, "keep_originals": True, **plain, **_crown(spec), **g}
        where = o.pop("where", {})
        o = {k: bool(v) if props[k].type == 'BOOLEAN' and not getattr(props[k], "is_array", False) else v
             for k, v in o.items() if k in props}
        out.append((tool, {k: to_metres(v) if k in lengths else v for k, v in o.items()}, obs, edges, where))
    return out
