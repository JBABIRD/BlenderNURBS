# SPDX-License-Identifier: GPL-3.0-or-later
"""Surface From Subdiv (Alias Surfaces palette, SubdivToNurbs): the subdivision surface of a cage as NURBS surfaces.

Pick a mesh (Object Mode: all of it) or select faces of it in Edit Mode. The surfaces are those of Blender's Subdivision
Surface modifier at its limit (`subdnurbs.py`): exact where every vertex has four edges, fitted at star points. The mesh's
creases, the modifier's Boundary Smooth and Use Creases, and the modifiers before it (Mirror ...) count; a mesh without the
modifier is taken as if it had one. With history the surfaces follow the cage: as long as its faces stay the same, every
surface keeps its place, degree and spans; else the surfaces are matched by nearness, new ones made and lost ones deleted.
"""
import hashlib
import json

import bpy
import numpy as np
from bpy.props import BoolProperty, FloatProperty, IntProperty, StringProperty

from . import renames

TOOL = "SUBDNURBS"
MARKS = "sc_settled"                # face attribute: the number of the settled area a face belongs to (subdsettle.py)
SETTLED_KEY = "sc_settled"          # on a surface: {"mesh", "id"} of its area
ROW = "sc_align_row"                # face attribute: a row of faces beyond a border, there for its curvature only (subdalign.py)
OUTER = "sc_outer"                  # face attribute: 1 for the hidden row outside a border (srfsubdiv.py), no part of the surface
PATTERN_KEY = "sc_subdiv"           # on the mesh: which faces a run subdivided again {run: {"cage": key, "again": lists}}


def modifier_of(ob):
    """The Subdivision Surface modifier that counts (the last one shown), or None."""
    subs = [m for m in ob.modifiers if m.type == 'SUBSURF' and m.show_viewport and m.subdivision_type == 'CATMULL_CLARK']
    return subs[-1] if subs else None


def cage(ob):
    """The mesh that is subdivided, in world space: a dict V, polys, creases, corners, smooth (Boundary Smooth All), base:
    True when it is the object's own mesh (its faces can be picked by number)."""
    sub = modifier_of(ob)
    before = [m for m in ob.modifiers if m.show_viewport and m != sub]
    if sub is not None:
        names = [m.name for m in ob.modifiers]
        before = [m for m in before if names.index(m.name) < names.index(sub.name)]
    tmp = None
    if before or ob.data.shape_keys is not None:                # evaluated on a copy that ends before the subdivision
        keep = {m.name for m in before}
        tmp = ob.copy()
        for m in list(tmp.modifiers):
            if m.name not in keep:
                tmp.modifiers.remove(m)
        bpy.context.scene.collection.objects.link(tmp)
    try:
        if tmp is not None:
            deps = bpy.context.evaluated_depsgraph_get()
            ev = tmp.evaluated_get(deps)
            me = ev.to_mesh()
        else:
            me = ob.data
        out = _read(me, np.array(ob.matrix_world, dtype=np.float64), sub is None or sub.use_creases)
        if tmp is not None:
            ev.to_mesh_clear()
    finally:
        if tmp is not None:
            bpy.data.objects.remove(tmp, do_unlink=True)
    out["smooth"] = sub is not None and sub.boundary_smooth == 'ALL'
    out["base"] = not before                                    # (shape keys move points only)
    return out


def _read(me, M, use_creases):
    V = np.empty(3 * len(me.vertices))
    me.vertices.foreach_get("co", V)
    V = V.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
    loops = np.empty(len(me.loops), dtype=np.int64)
    me.loops.foreach_get("vertex_index", loops)
    start, total = np.empty(len(me.polygons), dtype=np.int64), np.empty(len(me.polygons), dtype=np.int64)
    me.polygons.foreach_get("loop_start", start)
    me.polygons.foreach_get("loop_total", total)
    polys = [loops[a:a + n].tolist() for a, n in zip(start, total)]
    if np.linalg.det(M[:3, :3]) < 0.0:                          # mirrored by its scale: the faces keep pointing outwards
        polys = [p[::-1] for p in polys]
    creases = corners = None
    if use_creases:
        a = me.attributes.get("crease_edge")
        if a is not None and a.domain == 'EDGE' and len(a.data):
            c, e = np.empty(len(me.edges)), np.empty(2 * len(me.edges), dtype=np.int64)
            a.data.foreach_get("value", c)
            me.edges.foreach_get("vertices", e)
            on = np.flatnonzero(c > 0)
            if len(on):
                creases = (e.reshape(-1, 2)[on], 10.0 * c[on] ** 2)
        a = me.attributes.get("crease_vert")
        if a is not None and a.domain == 'POINT' and len(a.data):
            c = np.empty(len(me.vertices))
            a.data.foreach_get("value", c)
            corners = 10.0 * c ** 2 if (c > 0).any() else None
    marks = {}
    for name in (MARKS, OUTER, ROW):
        x = marks[name] = np.zeros(len(polys), dtype=np.int32)
        a = me.attributes.get(name)
        if a is not None and a.domain == 'FACE' and a.data_type == 'INT' and len(a.data) == len(x):
            a.data.foreach_get("value", x)
    return {"V": V, "polys": polys, "creases": creases, "corners": corners, "marks": marks[MARKS], "outer": marks[OUTER] > 0,
            "strip": marks[ROW] > 0, "raw": (loops.tobytes(), start.tobytes(), total.tobytes(), len(polys) and polys[0][0])}


_keys = {}              # {what _faces_key takes: its key}: every surface of a run asks for the same one, and 1000 faces took 2.5 ms


def _faces_key(c, spec):
    """What must stay the same for every surface to keep its place: the faces, the creases and the picked faces."""
    rest = []
    if c["creases"] is not None:
        rest.append(np.asarray(c["creases"][0], dtype=np.int64).tobytes() + np.asarray(c["creases"][1]).tobytes())
    if c["corners"] is not None:
        rest.append(np.asarray(c["corners"]).tobytes())
    if spec.get("mark"):
        rest.append((c["marks"] == spec["mark"]).tobytes())
    if c["outer"].any():
        rest.append(c["outer"].tobytes())
    rest.append(json.dumps([c["smooth"], spec.get("faces"), spec["tolerance"], spec["angle"], spec["levels"]]
                        + (["each"] if spec.get("each") else [])).encode())
    known = c["raw"], tuple(rest)
    if known not in _keys:
        h = hashlib.blake2b(digest_size=8)
        for p in c["polys"]:
            h.update(np.asarray([len(p)] + p, dtype=np.int64).tobytes())
        for b in rest:
            h.update(b)
        while len(_keys) > 3:
            _keys.pop(next(iter(_keys)))
        _keys[known] = h.hexdigest()
    return _keys[known]


_last = {}              # {key of the cage and options: result of subdnurbs.convert}


def result(spec):
    """The surfaces of a history spec: (subdnurbs.convert's dict, key of the faces); the pieces of a run share one."""
    from . import subdnurbs
    from .meshfit import _runs                                  # noqa: F401  (the runs in spec["faces"] are its)
    ob = bpy.data.objects.get(spec["meshes"][0])
    if ob is None or ob.type != 'MESH':
        raise ValueError("the mesh is missing")
    c = cage(ob)
    if not c["polys"]:
        raise ValueError("the mesh has no faces")
    kf = _faces_key(c, spec)
    key = (kf, hashlib.blake2b(c["V"].tobytes(), digest_size=8).hexdigest(), spec.get("batch"))
    if key in _last:
        return _last[key], kf
    picked = None
    if spec.get("mark"):
        picked = np.flatnonzero(c["marks"] == spec["mark"])
        if not len(picked):
            raise ValueError("the settled faces are gone from the mesh")
    elif spec.get("faces") is not None:
        if not c["base"]:
            raise ValueError("faces cannot be picked while modifiers come before the subdivision: pick the whole mesh, or apply them")
        runs = spec["faces"]
        picked = np.concatenate([np.arange(a, a + n) for a, n in zip(runs[::2], runs[1::2])])
        picked = picked[picked < len(c["polys"])]
        if not len(picked):
            raise ValueError("the picked faces are gone")
    elif c["strip"].any():                                      # (the whole mesh: without the rows of Subdiv Align Surface)
        picked = np.flatnonzero(~c["strip"])
    if c["outer"].any():
        picked = np.arange(len(c["polys"])) if picked is None else picked
        picked = picked[~c["outer"][picked]]
        if not len(picked):
            raise ValueError("only faces of the hidden outer row are picked")
    pattern = _patterns(ob).get(str(spec.get("batch")))
    again = pattern["again"] if pattern and pattern["cage"] == kf else None
    r = subdnurbs.convert(c["V"], c["polys"], c["creases"], c["corners"], c["smooth"], picked, spec["tolerance"], spec["angle"],
                          spec["levels"], again=again, each=bool(spec.get("each")))
    while len(_last) > 3:
        _last.pop(next(iter(_last)))
    _last[key] = r
    return r, kf


def _patterns(ob):
    try:
        return json.loads(ob.get(PATTERN_KEY, "{}"))
    except ValueError:
        return {}


def remember(ob, spec, r, kf):
    """The faces this run subdivided again, on the mesh: with the same faces the surfaces stay the same."""
    used = {str(json.loads(o["sc_build"]).get("batch")) for o in bpy.data.objects
            if "sc_build" in o and '"SUBDNURBS"' in o["sc_build"]}
    p = {k: v for k, v in _patterns(ob).items() if k in used}
    p[str(spec["batch"])] = {"cage": kf, "again": r["again"]}
    ob[PATTERN_KEY] = json.dumps(p, separators=(",", ":"))
    renames._sign(ob)                                           # (so that a copy by Blender is known for one)


def surface_of(r, i):
    du, dv, ku, kv, X = r["surfaces"][i]
    return (du, dv, list(map(float, ku)), list(map(float, kv)), X.shape[0], X.shape[1],
            [tuple(map(float, p)) for p in X.reshape(-1, 3)], None)


def note(r, i, mm):
    if r["kind"][i] == "exact":
        s = r["surfaces"][i]
        return f"Surface From Subdiv: exact, {len(s[4]) - s[0]} x {s[4].shape[1] - s[1]} spans"
    return f"Surface From Subdiv: at a star point (all of them within {r['gap'] * mm:.4f} mm, {r['angle']:.3f} degrees)"


def build(spec):
    """History: one surface of the run."""
    from .units import mm_per_unit
    r, _kf = result(spec)
    i = spec.get("piece", 0)
    if i >= len(r["surfaces"]):
        raise ValueError("the cage gives no such surface any more")
    return surface_of(r, i), note(r, i, mm_per_unit(bpy.context.scene))


def _middle(X):
    return np.asarray(X, dtype=np.float64).reshape(-1, 3).mean(axis=0)


def _run_of(o):
    """(number, mesh) of the run a surface with history came out of: copied together with its mesh it keeps the number."""
    spec = json.loads(o["sc_build"])
    return str(spec.get("batch")), spec["meshes"][0]


def sync(o, spec, running):
    """History of a run whose cage has other faces now: the old surfaces keep the new ones nearest to them, missing ones are
    made, surplus ones deleted (once in a history run). Returns the spec of `o`, None when it was deleted."""
    from .surftools import BUILD_KEY, make_or_update, surface_world
    done = running.setdefault("subdiv", set())
    run = str(spec.get("batch"))
    if (run, spec["meshes"][0]) in done:
        return json.loads(o[BUILD_KEY])
    done.add((run, spec["meshes"][0]))
    mesh = bpy.data.objects.get(spec["meshes"][0])
    try:
        r, kf = result(spec)
    except ValueError:
        return spec                                             # (its rebuild reports why)
    was = _patterns(mesh).get(run)
    if was and was["cage"] == kf:
        return spec
    obs = [b for b in bpy.data.objects if BUILD_KEY in b and '"SUBDNURBS"' in b[BUILD_KEY] and _run_of(b) == (run, mesh.name)]
    old = np.array([_middle(surface_world(b.name)[6]) for b in obs])
    new = np.array([_middle(s[4]) for s in r["surfaces"]])
    d = np.linalg.norm(old[:, None] - new[None], axis=2)
    piece, taken = {}, set()
    for x in np.argsort(d, axis=None, kind="stable"):
        i, j = divmod(int(x), len(new))
        if i not in piece and j not in taken:
            piece[i] = j
            taken.add(j)
    first = obs[min(piece)]
    rec, name, cols = first.get("sc_tool"), first.name, list(first.users_collection)
    last = max([json.loads(b["sc_tool"]).get("i", 0) for b in obs if "sc_tool" in b] or [0])
    mine, base = None, {k: v for k, v in spec.items() if k != "piece"}
    gone = [b for i, b in enumerate(obs) if i not in piece]
    for i, b in enumerate(obs):
        if i in piece:
            b[BUILD_KEY] = json.dumps({**base, "piece": piece[i]})
            if b == o:
                mine = {**base, "piece": piece[i]}
    for b in gone:
        for ch in list(b.children):
            bpy.data.objects.remove(ch, do_unlink=True)
        bpy.data.objects.remove(b, do_unlink=True)
    for j in sorted(set(range(len(new))) - taken):
        b = make_or_update(None, {**base, "piece": j}, name, cols)
        if SETTLED_KEY in first:
            b[SETTLED_KEY] = first[SETTLED_KEY]
        if rec:
            last += 1
            b["sc_tool"] = json.dumps({**json.loads(rec), "i": last})
        running["plan"].add(b.name)
    remember(mesh, spec, r, kf)
    return mine


def area_of(obs):
    """The other surfaces that came out of the same runs as these (one Surface From Subdiv, one settled area); copies without
    history and shells of copies count apart."""
    def run(o):
        x = _run_of(o) if '"SUBDNURBS"' in o.get("sc_build", "") else o.get(SETTLED_KEY)
        return (x, o.get("sc_shell")) if x else None
    mine = {run(o) for o in obs} - {None}
    return [o for o in bpy.data.objects if "sc_surface" in o and o not in obs and run(o) in mine] if mine else []


def converted(obs):
    """All of these surfaces came out of a cage (Surface From Subdiv, Settle Area)."""
    return all('"SUBDNURBS"' in o.get("sc_build", "") or SETTLED_KEY in o for o in obs)


def cages(context):
    """The picked meshes that are no NURBS cages or displays."""
    obs = [o for o in context.selected_objects if o.type == 'MESH'] or [context.active_object]
    return [o for o in obs if o is not None and o.type == 'MESH' and "sc_surface" not in o and "sc_curve" not in o
            and not o.get("sc_display")]


def selected_faces(obs):
    """{mesh: numbers of its faces selected in Edit Mode}; meshes without any are left out."""
    out = {}
    for o in obs:
        if o.mode != 'EDIT':
            continue
        o.update_from_editmode()
        sel = np.empty(len(o.data.polygons), dtype=bool)
        o.data.polygons.foreach_get("select", sel)
        if sel.any():
            out[o.name] = np.flatnonzero(sel).tolist()
    return out


def convert_mesh(op, context, o, more, history):
    """The surfaces of one mesh with a tool's options (tolerance, angle, levels): (objects, what to report, True for a warning)."""
    from .surftools import BUILD_KEY, make_or_update
    from .units import mm_per_unit
    mm = mm_per_unit(context.scene)
    spec = {"tool": TOOL, "curves": [], "surfaces": [], "meshes": [o.name], "tolerance": op.tolerance, "angle": op.angle,
            "levels": op.levels, "batch": _run_number(), **more}
    if getattr(op, "per_face", False):
        spec["each"] = True                                     # (histories without it: the largest rectangles, as made)
    r, kf = result(spec)
    if history:                                                 # (first: their history may run while they are made)
        remember(o, spec, r, kf)
    new = [make_or_update(None, {**spec, "piece": i}, "subdiv_srf", list(o.users_collection)) for i in range(len(r["surfaces"]))]
    if not history:
        for s in new:
            del s[BUILD_KEY]
    n, k = r["kind"].count("exact"), r["kind"].count("fit")
    t = f"{n} exact" + (f", {k} at star points within {r['gap'] * mm:.4f} mm and {r['angle']:.3f} degrees" if k else "")
    if r["over"]:
        t += f" ({r['over']} star point(s) over the limits)"
    if r["flat"]:
        t += f"; {r['flat']} point(s) with two edges only: dissolve them, no smooth surface goes through there"
    return new, t, bool(r["over"] or r["flat"])


def finish(context, obs):
    """These objects picked."""
    from . import remember_selection
    for x in context.selected_objects:
        x.select_set(False)
    for s in obs:
        s.select_set(True)
    context.view_layer.objects.active = obs[0]
    remember_selection(context.view_layer)


class SURFCORE_OT_surface_from_subdiv(bpy.types.Operator):
    """Surface From Subdiv: the subdivision surface of the picked mesh, or of the faces selected in Edit Mode, as NURBS surfaces:
    exact where every point has four edges, fitted at star points"""
    bl_idname = "surfcore.surface_from_subdiv"
    bl_label = "Surface From Subdiv"
    bl_options = {'REGISTER', 'UNDO'}
    tolerance: FloatProperty(name="Tolerance", default=0.00001, min=1e-9, unit='LENGTH', precision=5,
                             description="Star points: largest distance from the subdivision surface (0.01 mm)")
    angle: FloatProperty(name="Tangent Angle", default=0.1, min=0.001, max=5.0, precision=3,
                         description="Star points: largest angle between neighbouring surfaces, in degrees")
    levels: IntProperty(name="Subdivide", default=3, min=0, max=5,
                        description="How often the faces at a star point may be subdivided to keep the tolerances")
    per_face: BoolProperty(name="One Surface per Face", default=True,
                           description="As Alias: every face of the cage gives its own surface; off: neighbouring faces are gathered "
                                       "into the largest rectangles, one surface with a span per face (fewer surfaces, the same shape)")
    keep_original: BoolProperty(name="Keep Original", default=True, description="The mesh stays; off: it is hidden")
    create_history: BoolProperty(name="Create History", default=True, description="The surfaces follow the mesh")
    sc_edit_mode = True                 # starts from Edit Mode too, with the faces selected there
    META_KEEP = ("faces",)
    faces: StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})      # {mesh: [first, count, ...]} picked in Edit Mode

    def draw(self, context):
        lay = self.layout
        for p in ("per_face", "tolerance", "angle", "levels", "keep_original", "create_history"):
            lay.prop(self, p)

    def execute(self, context):
        obs = cages(context)
        if getattr(self, "sc_reopen", "") and not self.properties.is_property_set("per_face"):     # Query Edit: as it was made
            b = bpy.data.objects.get(json.loads(self.sc_reopen).get("ob", ""))
            if b is not None and "sc_build" in b:
                self.per_face = bool(json.loads(b["sc_build"]).get("each"))
        if not obs:
            self.report({'WARNING'}, "Surface From Subdiv: pick a mesh first")
            return {'CANCELLED'}
        if context.mode == 'EDIT_MESH':                         # the faces picked there, then as in Object Mode
            from .meshfit import _runs
            sel = selected_faces(obs)
            if not sel:
                self.report({'WARNING'}, "Surface From Subdiv: select the faces of the area")
                return {'CANCELLED'}
            bpy.ops.object.mode_set(mode='OBJECT')              # ([]: all of it)
            self.faces = json.dumps({n: [] if len(f) == len(bpy.data.objects[n].data.polygons) else _runs(f) for n, f in sel.items()})
            return self.execute(context)
        faces = json.loads(self.faces) if self.faces else {}
        if faces:
            obs = [o for o in obs if o.name in faces]
        made, notes, warn = [], [], False
        for i, o in enumerate(obs):
            try:
                new, text, bad = convert_mesh(self, context, o, {"faces": faces.get(o.name) or None, "idx": i}, self.create_history)
            except ValueError as e:
                self.report({'WARNING'}, f"Surface From Subdiv: {o.name}: {e}")
                continue
            made += new
            notes.append(text)
            warn |= bad
            if not self.keep_original:
                o.hide_set(True)
        if not made:
            return {'CANCELLED'}
        finish(context, made)
        self.report({'WARNING'} if warn else {'INFO'}, f"Surface From Subdiv: {len(made)} surfaces, " + "; ".join(notes))
        return {'FINISHED'}


def _run_number():
    last = 0
    for o in bpy.data.objects:
        if "sc_build" in o and '"SUBDNURBS"' in o["sc_build"]:
            last = max(last, int(json.loads(o["sc_build"]).get("batch") or 0))
    return last + 1


def register():
    from .prompts import prepare
    bpy.utils.register_class(prepare(SURFCORE_OT_surface_from_subdiv))


def unregister():
    bpy.utils.unregister_class(SURFCORE_OT_surface_from_subdiv)
