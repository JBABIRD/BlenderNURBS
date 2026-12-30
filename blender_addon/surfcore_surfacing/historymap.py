# SPDX-License-Identifier: GPL-3.0-or-later
"""Query Edit on objects of older files: the tool and its options read from the stored history (history.py, candidates).

Since v0.434.0 a tool writes itself down on what it builds (key sc_tool); before, the history (sc_build) held only what
the rebuild needs. What is read here is a guess that history.reopen tests: the tool has to come to the same history,
otherwise the next guess is tried, and after the last one the window with the history's own options opens."""
import json
import math

TOOLS = {
    "ACCEL": "accelerated_surface", "ALIGN": "curve_align", "BALLCORNER": "ball_corner", "BRIDGEFILLET": "bridge_fillet",
    "COMBINE": "combine_surfaces", "CURVEFILLET": "curve_fillet", "CORNERBLEND": "corner_blend", "DRAFT": "draft", "EXTRUDE": "extrude", "EXTRUDEPATH": "extrude",
    "FILL": "fill_surface", "FILLET": "surface_fillet", "FILLETSET": "surface_fillet", "FILLETFLANGE": "fillet_flange", "FIT": "curve_fit",
    "FITSCAN": "fit_scan", "FLANGE": "flange", "GEOMAP": "geometry_mapping", "MESHCOLLAR": "mesh_collar",
    "MESHPROJCURVE": "mesh_project_curve", "MESHPROJNORMAL": "mesh_project_normal", "MIRROR": "mirror",
    "MULTIBLEND": "multi_blend", "MULTIBLEND3": "multi_blend", "OBJOFFSET": "object_offset", "OBJOFFSET_CURVE": "object_offset",
    "OFFSET": "surface_offset", "OFFSETWALL": "surface_offset", "OFFSET_CURVE": "curve_offset", "OFFSET_CHAIN": "curve_offset",
    "PANELGAP": "panel_gap", "PLANAR": "set_planar", "PROFILE": "profile", "PROFILETOUCH": "profile",
    "PROFILEBLEND": "profile_blend", "RAIL": "rail", "REFIT": "refit_surfaces", "REVOLVE": "revolve", "SKIN": "skin",
    "SQUARE": "square", "SRFMESH": "surface_from_mesh", "SUBDNURBS": "surface_from_subdiv", "SRFSUBDIV": "nurbs_to_subdiv", "SYMFILLET": "symmetric_fillet",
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


def _array(ob, sp):
    """(tool, options in scene units, picks) of an array copy: every original of the array in order, then the paths or surfaces."""
    import bpy
    import json
    tool = {"ARRAY": "array_tool", "PATH": "path_array", "SURFACE": "surface_array"}[sp["kind"]]
    first = [sp["ref"]]
    for o in bpy.data.objects:
        if "sc_build" in o and sp["group"] in o["sc_build"]:
            s = json.loads(o["sc_build"])
            if s.get("group") == sp["group"] and s["source"] not in first:
                first.append(s["source"])
    o = dict(sp["opts"])
    if o.get("edges"):                                  # (the edge that was clicked, also when the surface has moved since)
        o["edge"] = next(iter(o["edges"].values()))
    return "surfcore." + tool, {**o, "direction_set": True, "side_set": True, "half_gap_2": False}, first + [n for n in sp["inputs"] if n not in first]


def _revolve(sp):
    import json
    k, _s = _axis(sp["axis"])
    if k is None or sp.get("start"):
        return []
    o = {"axis": k, "sweep": sp["sweep"], "degree": sp["degree"], "spans": sp["spans"], "pitch": sp.get("pitch", 0.0)}
    if sp.get("periodic"):
        o.update(periodic=True, periodic_degree=sp["periodic"][0], periodic_spans=sp["periodic"][1])
    at = json.dumps({"LOCAL|" + k + "|": {sp["curves"][0]: [sp["origin"], sp["axis"]]}})
    return [{**o, "axis_space": a} for a in ("LOCAL", "GLOBAL")] + [{**o, "axis_space": "LOCAL", "sc_axis": at}]     # (the curve moved since)


def _multi_blend(sp):
    o = {"single_surface": sp["tool"] == "MULTIBLEND", "chain_select": sp.get("chain", True)}
    if sp["tool"] == "MULTIBLEND":
        return [{**o, "degree": sp["degree"], "tol": sp["tol"], "max_spans": sp["max_spans"],
                 "degree_v": sp.get("degree_v", 0), "edge_continuity": sp.get("continuity", "G1")}]
    o.update(split_type=sp.get("split", "PARAMETER"), seam_continuity="G2" if sp.get("seam_g2") else "G1",
             edge_continuity="G2" if sp.get("edge_g2") or sp.get("two_g2") else "G1", inner_curvature=bool(sp.get("inner_g2")),
             two_rule="" if sp.get("edge_g2") else "G2",                # (a hole with two sides of before two_g2)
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


def _trim_type(sp):
    return {"trim_type": "COS" if sp.get("cos") else "AUTOMATIC" if sp.get("retrim") else "OFF"}


def _range_explicit(sp):
    """Bridge Fillet and Symmetric Fillet: Modify range and Explicit Control."""
    o, r, e = _trim_type(sp), sp.get("range"), sp.get("explicit")
    o.update({"modify_range": True, "range_start": r[0], "range_end": r[1]} if r else {"modify_range": False})
    o.update({"explicit": True, "u_degree": e[0], "v_degree": e[1], "max_spans": e[2]} if e else {"explicit": False})
    if sp.get("ends"):                          # (Bridge Fillet's Start and End)
        o.update(zip(("flow_start", "flow_end"), ("EXTEND" if x else "DEFAULT" for x in sp["ends"])))
    return [o]


def _fillet(sp):
    from .filletflow import from_spec
    o = {**_trim_type(sp), **from_spec(sp)}
    if sp["tool"] == "FILLETSET":
        import json
        o.update(set_a=json.dumps(sp["set_a"]), set_b=json.dumps(sp["set_b"]))
        if sp.get("radii") and sp.get("constant"):      # Arc (Chord) or Build Theoretical (not Variable) with several surfaces on a side
            kind = sp.get("kind", "THEO_CHORD")
            sec = _variable_section({**sp, "section": str(sp.get("section") or "G1_TANGENT").replace("_ARC", "")
                                     if str(sp.get("section")).startswith("G1_") else sp.get("section")})
            o.update(variable=False, construction="BUILD_THEO" if kind.startswith("THEO_") else "ARC_CHORD", chordal_type=kind.split("_")[-1],
                     chord_distance=sp["radii"][0][1], section=sec.pop("variable_section"), **sec)
            if not kind.startswith("THEO_"):
                o["use_min_radius"] = bool(sp.get("min_radius"))
                if sp.get("min_radius"):
                    o["min_radius"] = sp["min_radius"]
            if sp.get("surface_type"):
                o["surface_type"] = sp["surface_type"]
            return [o]
        if sp.get("radii"):                             # Variable with several surfaces on a side
            from .units import mm_per_unit
            pts = sorted(sp["radii"])
            kind = sp.get("kind")                       # what the points are (none: the ball's radius)
            o.update(variable=True, radius=pts[0][1], end_radius=pts[-1][1], mid_radius=0.0,
                     construction="ARC_CHORD" if kind in ("CHORD", "TANGENT") else "BUILD_THEO" if kind in ("THEO_CHORD", "THEO_TANGENT") else "RADIUS",
                     variable_specify="CENTER" if kind == "CENTER" else "RADIUS",
                     radius_points=", ".join(f"{t!r} {r * mm_per_unit()!r}" for t, r in pts[1:-1]))
            if kind in ("THEO_CHORD", "THEO_TANGENT"):
                o["chordal_type"] = kind[5:]
            if kind in ("CHORD", "TANGENT"):
                o["chordal_type"] = kind
                o["use_min_radius"] = bool(sp.get("min_radius"))
                if sp.get("min_radius"):
                    o["min_radius"] = sp["min_radius"]
            if sp.get("surface_type"):
                o["surface_type"] = sp["surface_type"]
            arc = {"G1_TANGENT_ARC": "G1_TANGENT", "G1_CIRCULAR_ARC": "G1_CIRCULAR"}      # Arc (Chord)'s G1 sections
            o.update(_variable_section({**sp, "section": arc.get(sp.get("section"), sp.get("section"))}))
        return [o]
    if sp.get("end_radius"):                            # a variable fillet: the radii its manipulators set
        from .units import mm_per_unit
        o.update(variable=True, radius=sp["radius"], end_radius=sp["end_radius"], mid_radius=0.0,
                 radius_points=", ".join(f"{t!r} {r * mm_per_unit()!r}" for t, r in sp.get("mids") or []))
        o.update(_variable_section(sp))
        o.update(_variable_more(sp))
    return [{**o, "flip_a": a, "flip_b": b} for a, b in ((False, False), (True, False), (False, True), (True, True))] + [o]


def _variable_more(sp):
    """A variable fillet's Construction Type, Specify, Explicit Control and Crown (spec keys as fillet_call takes them)."""
    o = {"construction": "BUILD_THEO" if sp.get("theoretical") else "ARC_CHORD" if sp.get("width") else "RADIUS",
         "variable_specify": "CENTER" if sp.get("kind") == "CENTER" else "RADIUS"}
    if sp.get("theoretical") or sp.get("width"):
        o["chordal_type"] = sp.get("theoretical") or sp.get("width")
        o["use_min_radius"] = bool(sp.get("min_radius"))
        if sp.get("min_radius"):
            o["min_radius"] = sp["min_radius"]
    e = sp.get("explicit")
    o["explicit_control"] = bool(e)
    if e:
        o.update(u_degree=e[0], v_degree=e[1], uniform=e[2] > 0, max_spans=e[3])
        if e[2] > 0:
            o["spans"] = e[2]
    if sp.get("crown"):
        o.update({k: v for k, v in _crown(sp).items() if k != "crown_type"})
    return o


def _variable_section(sp):
    """A variable fillet's section (spec "section", "form" as fillet_call takes them) as the operator's options."""
    name, _c, value = str(sp.get("section") or "G1_CIRCULAR").partition(":")
    o = {}
    for side in ("_SIDE1", "_SIDE2"):
        if name.endswith(side):
            name, o["curvature"] = name[:-len(side)], side[1:]
    o["variable_section"] = name
    if name in ("LEAD", "BIAS"):
        o["knee_ratio"] = sp.get("form", 1.0)
    elif name != "G1_CIRCULAR":
        o["form"] = sp.get("form", 0.5)
    if value and name == "BIAS":
        o["bias_factor"] = float(value)
    if value and name == "CURVATURE_ARC":
        o["range_factor"] = float(value)
    return o


def _profile(sp):
    import json
    return [{"manips": json.dumps(sp["manips"]) if sp.get("manips") else ""}]


def _sym_fillet(sp):
    r = "center_radius" if sp["section"] == "G1_TANGENT" else "radius"
    return [{r: sp["radius"], "plane": sp["plane"], "section": sp["section"], "form": sp["form"], "flip": f, **_trim_type(sp)}
            for f in (False, True)]


def _corner_blend(sp):
    return [{k: "TRIM" if sp.get(k, True) else "OFF" for k in ("base_trim", "blend_trim")}]


def _draft(sp):
    if sp.get("normal"):
        return [{"draft_type": "NORMAL", "flip": sp.get("side", 1.0) < 0}]
    o = {"flip": sp.get("side", 1.0) < 0, "side_rule": "", "radial": bool(sp.get("radial")), "angle_calc": "ROT" + sp.get("rot", "3D"),
         "refit": bool(sp.get("refit"))}
    if sp.get("picked_vector"):
        return [{**o, "pull": "PICKED", "picked_vector": sp["picked_vector"]}]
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


def _curve_fillet(sp):
    import bpy
    from . import to_world
    from .curveedit import _at, _sc, _state_curve, world
    o, rt = {"trim": bool(sp.get("retrim") or sp.get("keep")), "keep_original": bool(sp.get("keep")), "sc_view": sp["view"],
             "space_rule": sp.get("space", "")}, sp.get("retrim") or {}
    if sp.get("rule") is None:                          # (the radius was the ball's there for these two; G1 Tangent had no Form Factor)
        o.update(offset=sp["radius"], **({"form": 1.0} if sp["section"] == "TANGENT" else {}))
    else:
        o.update(degree=sp["degree"], explicit=sp["degree"] != 5)
    where = {}                                          # (the pick's place on the curve as it is now, uncut)
    for n, f in zip(sp["curves"], sp["near"]):
        src = bpy.data.objects.get(n)
        if src is None:
            return [o]
        c = _state_curve(rt[n]) if n in rt else world(src)
        p = _sc().curve_eval(c, _at(c, f), 0)[0]
        where[n] = list(to_world(src, [p])[0]) if n in rt else list(p)
    return [{**o, "where": where}]


def _curve_offset(sp):
    d = sp["distance"]
    o = {"distance": abs(d), "flip": d < 0}
    return [{**o, "both": b, "sc_view": sp.get("normal") or (0.0, 0.0, 1.0)} for b in (False, True)]


def _tubular(sp):
    import bpy
    from .tuboffset import points_text
    per = sp.get("periodic")
    o = {**({"tangent_factor": sp["tfac"], "normal_factor": sp["nfac"], "old_offsets": False} if "tfac" in sp else
            {"tangent_offset": sp.get("toff", 0.0), "normal_offset": sp.get("noff", 0.0), "old_offsets": True}),
         "radius_points": points_text(sp.get("radii") or [], bpy.context.scene),
         "end_rule": sp.get("ends", "")}
    if sp["tool"] == "TUBOFF":
        o.update(surface=sp["kind"], periodic=bool(per), **({"v_degree": per[0], "v_spans": per[1], "seam_angle": per[2]} if per else {}))
    return [o]


def _cos_offset(sp):
    if "measure" in sp:
        return [{"distance": sp["radius"], "flip": sp["side"] < 0, "both": b, "measure": sp["measure"]} for b in (False, True)]
    return _tubular(sp)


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
    if ln.get("rule") == "ALIAS":
        o = ln["opts"]
        auto = {"stretch": {"kind": "EDGE", "se": ln["slave_edge"], "me": ln.get("stretch")},
                "CURVE": {"kind": "CURVE", "se": ln["slave_edge"]}}.get("stretch" if ln.get("stretch") else mode)
        return [{**({"sc_auto": json.dumps(auto)} if auto else {}), "continuity": ln["level"], "tangent_scale": ln.get("tangent_scale", 1.0), "slave_edge": ln["slave_edge"], "alignment_type": "EDGE",
                 "master_edge": "AUTO" if mode in ("COS", "CURVE") else ln["master_edge"], "explicit_control": not ln.get("refine_tol"),
                 "lock_position": o["lock_position"], "tangent_balance": o["tangent_balance"], "partial": o["partial"],
                 "use_influence": True, "influence": o["influence"], "blending": o["blend_rows"] > 0, "blend_rows": o["blend_rows"],
                 "blend_factor": o["blend_factor"], "start_mode": ln["ends"][0], "end_mode": ln["ends"][1],
                 "vector_constraint": bool(ln.get("vector")), "vector": ln.get("vector") or "VIEW", "picked_vector": ln.get("picked_vector", ""),
                 "sc_view": ln["dir"] if ln.get("vector") == "VIEW" else (0.0, 0.0, -1.0)}]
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
    "SYMFILLETLINE": _range_explicit, "BRIDGEFILLET": _range_explicit,
    "SKIN": lambda sp: [{"multiple": "bezier" in sp, "chain_rule": "ALIAS2027" if "piece" in sp else "", "section_rule": sp.get("sections", ""),
                         **_crown(sp)}],
    "ALIGN": lambda sp: [{"continuity": sp["level"], "sc_ends": f'["{sp["slave_end"]}", "{sp["master_end"]}"]',
                          "attach": sp.get("attach", 1.0 if sp["master_end"] == "end" else 0.0), "curve_type": sp.get("type", "UV"),
                          **({"sc_view": sp["dir"]} if sp.get("vector") == "VIEW" else {})}],
    "VAROFFSET": lambda sp: [dict(zip(("d00", "d10", "d01", "d11"), sp["corners"]))],
    "CORNERBLEND": _corner_blend, "DRAFT": _draft, "TRIM": _trim, "CURVEFILLET": _curve_fillet, "OFFSET_CURVE": _curve_offset, "OFFSET_CHAIN": _curve_offset,
    "TUBOFF": _tubular, "TUBOFFCOS": _cos_offset, "OFFSET": _surface_offset, "OFFSETWALL": _surface_offset, "COMBINE": _combine,
    "SRFMESH": _from_mesh, "FILLETFLANGE": lambda sp: [{"wall_rule": "ALIAS2027" if sp.get("ball") else ""}],
    "TFLANGE": lambda sp: [{"wall_rule": "ALIAS2027" if sp.get("ball") else ""}],
    "PANELGAP": lambda sp: [{"run_rule": "ALIAS2027" if sp.get("smooth") else ""}],
    "PROFILEBLEND": lambda sp: [{"span_rule": "ALIAS2027" if sp.get("one_span") else ""}],
    "SUBDNURBS": lambda sp: [{"tolerance": sp["tolerance"], "angle": sp["angle"], "levels": sp["levels"],
                           "per_face": bool(sp.get("each")), "faces": json.dumps({sp["meshes"][0]: sp["faces"]}) if sp.get("faces") else ""}],
    "MESHPROJCURVE": lambda sp: [{"direction": "VIEW", "sc_view": [s * x for x in sp["dir"]]} for s in (-1.0, 1.0)],
    "FIT": lambda sp: [{"start": sp.get("range", [0.0, 1.0])[0], "end": sp.get("range", [0.0, 1.0])[1],
                        "join": len(sp["curves"]) > 1, "fit_rule": sp.get("fit_rule", "")}],
    "PROJECT": lambda sp: [{"fit_rule": sp.get("fit_rule", "") if sp.get("create") == "CURVES" and sp.get("curve_method") == "FIT" else "ALIAS2027"}],
    "GEOMAP": lambda sp: [{"surface_u": "XYZ"[sp["iu"]], "surface_v": "XYZ"[sp["iv"]], "mapping_type": sp["type"],
                           "map_min_u": sp["min"][0], "map_min_v": sp["min"][1], "map_max_u": sp["max"][0],
                           "map_max_v": sp["max"][1]}],
}


def _edges(sp):
    """The surface edges among the inputs [(surface, edge)]."""
    out = []
    srf = sp.get("surfaces") or []
    for it in sp.get("inputs") or []:
        if not isinstance(it, str) and it[0] == "E":            # (Array's are plain names)
            out.append([it[1], it[2]])
    for it in sp.get("items") or []:
        if it[0] == "E":
            out.append([srf[it[1]], it[2]])
    if sp.get("edge") and srf and sp["tool"] != "OFFSETWALL":
        out.append([srf[0], sp["edge"]])
    return out


def from_history(ob, key, spec):
    """[(tool, options in metres, picked objects, picked edges, where they were clicked)] that may have built `ob` from its history `spec`."""
    from .history import _cls, _props
    from .units import to_metres
    if key == "sc_sblend":
        tool, guesses = "surfcore.blend_surface", _blend_surface(spec)
        obs, edges = [spec["a"], spec["b"]], []
    elif key is None and "master" in spec:              # Align: the link of a surface
        tool, guesses, edges = "surfcore.align", _align(spec), []
        obs = [ob.name, spec.get("cos") if spec.get("mode") == "COS" else spec["master"]]
    elif key == "sc_corner":
        tool, guesses, obs, edges = "surfcore.corner_fill", [{}], list(spec["blends"]), []
    elif key == "sc_stitch":
        props, lengths = _props("surfcore.stitch_seam"), getattr(_cls("surfcore.stitch_seam"), "_sc_length_defaults", {})
        return [("surfcore.stitch_seam", {k: to_metres(v) if k in lengths else v for k, v in spec.items() if k in props},
                 [*spec["curves"], *spec["surfaces"]], [], {})]
    else:
        name = spec.get("tool")
        if name == "ARRAYCOPY":
            tool, o, obs = _array(ob, spec)
            lengths, props = getattr(_cls(tool), "_sc_length_defaults", {}), _props(tool)
            return [(tool, {k: to_metres(v) if k in lengths else v for k, v in {"create_history": True, **o}.items() if k in props}, obs, [], {})]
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
            if spec.get("surfaces") or "attach" in spec:
                tool = "surfcore.align"
        elif name == "TUBOFFCOS":                       # (the surface is the curve's own)
            obs = list(spec["curves"])
        try:
            guesses = SPECIAL[name](spec) if name in SPECIAL else [{}]
        except (KeyError, IndexError, TypeError):
            return []
    from .trimedge import is_trim
    ends = [spec.get("edge_a"), spec.get("edge_b")]
    if any(isinstance(e, str) and is_trim(e) for e in ends):      # trim edges are picked, they are no choice in the options
        srf = [spec["a"], spec["b"]] if key == "sc_sblend" else [spec["surfaces"][0], spec["surfaces"][-1]]
        edges = [list(x) for x in zip(srf, ends)]
        obs = [n for n in obs if n not in srf]
        spec = {k: v for k, v in spec.items() if k not in ("edge_a", "edge_b")}
        guesses = [{k: v for k, v in g.items() if k not in ("edge_a", "edge_b")} for g in guesses]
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
