# SPDX-License-Identifier: GPL-3.0-or-later
"""NURBS to Subdiv (Alias Subdivision palette, SurfaceToSubdiv): the picked surfaces as a cage with a Subdivision Surface modifier
whose limit surface they are (`nurbssubd.py`): exact for even cubic surfaces, else fitted, the largest deviation is reported.

Surfaces that touch along their edges become one cage. A border across which the surface is curved needs a row of faces outside
it (Catmull-Clark borders have no curvature across): they carry the face attribute "sc_outer" = 1, and a Geometry Nodes modifier
behind the subdivision leaves them out; Surface From Subdiv does so too. Trimmed surfaces are converted whole.

Alias' options and defaults: prefs mo_surface_to_subdiv_* (spans_u / v 2, smooth on, max_gap_tolerance 1, short_edge_tolerance 0.3,
show_deviation off, history, auto_recalc, create_metadata on); reparam_type / _value: their meaning is not known, not built. Nothing
here is compared with Alias. Explicit Control (off: as many spans as Tolerance asks for) and Exact Borders are Surfcore's own.
"""
import hashlib
import json

import bpy
import numpy as np
from bpy.props import BoolProperty, FloatProperty, IntProperty, StringProperty

from .subdsurf import OUTER

TOOL = "SRFSUBDIV"
GROUP = "Surfcore Outer Row"
MADE_KEY = "sc_subdiv_made"             # on the cage: what it looked like when it was built {"mesh", "spec", "rows"}
OPTIONS = ("tolerance", "explicit", "spans_u", "spans_v", "max_gap", "short_edge", "smooth", "border")
NOTICED = 2e-3                          # mm: what single precision may cost before it is told


def surface(name):
    """A surface in world space as nurbssubd takes it."""
    from .surftools import surface_world
    du, dv, ku, kv, nu, nv, X, w = surface_world(name)
    return (du, dv, ku, kv, np.asarray(X, dtype=np.float64).reshape(nu, nv, 3), None if w is None else np.asarray(w, dtype=np.float64).reshape(nu, nv))


_last = {}              # {key of the surfaces and options: result of nurbssubd.convert}


def result(spec, rows=None):
    """The cage of a history spec. rows: the spans it had, kept while they are enough."""
    from .nurbssubd import convert
    S = [surface(n) for n in spec["surfaces"]]
    turned = bool(bpy.data.objects[spec["surfaces"][0]].get("sc_opposite"))
    h = hashlib.blake2b(json.dumps([turned, rows, *(spec[k] for k in OPTIONS)]).encode(), digest_size=12)
    for s in S:
        for a in s:
            h.update(b"-" if a is None else np.asarray(a, dtype=np.float64).tobytes())
    key = h.hexdigest()
    if key not in _last:
        r = convert(S, tol=spec["tolerance"], spans=(spec["spans_u"], spec["spans_v"]) if spec["explicit"] else None, gap=spec["max_gap"],
                    short=spec["short_edge"], smooth=spec["smooth"], border=spec["border"], turned=turned, rows_before=rows)
        while len(_last) > 7:
            _last.pop(next(iter(_last)))
        _last[key] = r
    return _last[key]


def _shape(me):
    """The mesh's points and faces as a key."""
    co, lv = np.empty(3 * len(me.vertices), dtype=np.float32), np.empty(len(me.loops), dtype=np.int32)
    me.vertices.foreach_get("co", co)
    me.loops.foreach_get("vertex_index", lv)
    return hashlib.blake2b(co.tobytes() + lv.tobytes(), digest_size=8).hexdigest()


def _spec_key(spec):
    return json.dumps([len(spec["surfaces"]), *(spec[k] for k in OPTIONS)])        # (no names: a surface may be renamed)


def _noise(X):
    """What Blender's subdivision of points X (local, single precision) may be off, in mm: four steps of its numbers, as measured 50 m from the
    origin (steps of 0.004 mm there, 0.015 mm off)."""
    from .units import mm_per_unit
    return 4.0 * float(np.spacing(np.float32(np.abs(X).max()))) * mm_per_unit(bpy.context.scene)


def _place(ob, r):
    """A new cage further than 8 m from the origin gets its own origin in its middle: from there its points are exact."""
    from mathutils import Matrix
    if _noise(r["V"]) > NOTICED:
        ob.matrix_world = Matrix.Translation(r["V"].mean(axis=0).astype(np.float32).tolist())


def _stored(ob, r):
    """The result as Blender holds it: a cage whose origin is far away is not exact any more (`rounded`)."""
    from .units import mm_per_unit
    co = np.empty(3 * len(ob.data.vertices), dtype=np.float32)
    ob.data.vertices.foreach_get("co", co)
    if _noise(co) <= NOTICED:
        return r
    M = np.array(ob.matrix_world, dtype=np.float64)
    d, where = r["measured"](co.reshape(-1, 3).astype(np.float64) @ M[:3, :3].T + M[:3, 3])
    return {**r, "deviation": max(d, r["deviation"]) + _noise(co) / mm_per_unit(bpy.context.scene), "where": where, "rounded": True}


def fill(ob, r, spec):
    """The cage's points, faces, creases and the marks of its outer row put into the object. Returns the result as it is there (_stored)."""
    M = np.array(ob.matrix_world.inverted(), dtype=np.float64)
    V, F = r["V"] @ M[:3, :3].T + M[:3, 3], np.asarray(r["F"], dtype=np.int32)
    if ob.matrix_world.determinant() < 0.0:
        F = F[:, ::-1]
    me = ob.data
    me.clear_geometry()
    me.vertices.add(len(V))
    me.loops.add(F.size)
    me.polygons.add(len(F))
    me.vertices.foreach_set("co", V.astype(np.float32).ravel())
    me.loops.foreach_set("vertex_index", F.ravel())
    me.polygons.foreach_set("loop_start", np.arange(0, F.size, 4, dtype=np.int32))
    me.update(calc_edges=True)
    me.polygons.foreach_set("use_smooth", np.ones(len(F), dtype=bool))
    if r["creases"]:
        e = np.empty(2 * len(me.edges), dtype=np.int32)
        me.edges.foreach_get("vertices", e)
        n = len(V)
        e = np.sort(e.reshape(-1, 2).astype(np.int64), axis=1) @ [n, 1]
        c = np.array(r["creases"], dtype=np.int64) @ [n, 1]
        me.attributes.new("crease_edge", 'FLOAT', 'EDGE').data.foreach_set("value", np.isin(e, c).astype(np.float32))
    if r["corners"]:
        c = np.zeros(len(V), dtype=np.float32)
        c[r["corners"]] = 1.0
        me.attributes.new("crease_vert", 'FLOAT', 'POINT').data.foreach_set("value", c)
    if r["outer"]:
        o = np.zeros(len(F), dtype=np.int32)
        o[-r["outer"]:] = 1
        me.attributes.new(OUTER, 'INT', 'FACE').data.foreach_set("value", o)
    me.update()
    _modifiers(ob, bool(r["outer"]))
    ob[MADE_KEY] = json.dumps({"mesh": _shape(me), "spec": _spec_key(spec), "rows": r["rows"]})
    return _stored(ob, r)


def _modifiers(ob, outer):
    from .subdsettle import _group
    from .subdsurf import modifier_of
    sub = modifier_of(ob)
    if sub is None:
        sub = ob.modifiers.new("Subdivision", 'SUBSURF')
        sub.levels = sub.render_levels = 2
    sub.use_limit_surface = sub.use_creases = True
    sub.boundary_smooth = 'PRESERVE_CORNERS'                    # (the cage's corners are the surface's)
    sub.quality = max(sub.quality, min(10, max(sub.levels, sub.render_levels)))
    m = next((m for m in ob.modifiers if m.type == 'NODES' and m.node_group is not None and m.node_group.name.startswith(GROUP)), None)
    if outer and m is None:
        m = ob.modifiers.new(GROUP, 'NODES')
        m.node_group = _group(GROUP, OUTER)
        ob.modifiers.move(len(ob.modifiers) - 1, [x.name for x in ob.modifiers].index(sub.name) + 1)
    elif not outer and m is not None:
        ob.modifiers.remove(m)


def note(r, mm):
    n = len(r["F"]) - r["outer"]
    t = f"{n} faces, " + ("exact" if r["exact"] and not r.get("rounded") else f"largest deviation {r['deviation'] * mm:.4f} mm")
    if r.get("rounded"):
        t += " (its origin is far away: Blender keeps a mesh's points in single precision)"
    return t + (" (over the tolerance)" if r["over"] else "")


def update(ob, spec):
    """History: the cage built again from its surfaces (surftools._rebuild). One that was changed by hand stays as it is, unless the
    tool's options were changed since."""
    from . import REPORT_KEY
    from .units import mm_per_unit
    try:
        made = json.loads(ob.get(MADE_KEY, "{}"))
    except ValueError:
        made = {}
    if ob.mode == 'EDIT':
        raise ValueError("the cage is in Edit Mode: it follows its surfaces with their next change")
    same = made.get("spec") == _spec_key(spec)
    if same and made.get("mesh") != _shape(ob.data):
        raise ValueError("the cage was changed by hand: it does not follow its surfaces any more (Query Edit builds it again)")
    r = result(spec, made.get("rows") if same else None)
    r = fill(ob, r, spec)
    ob[REPORT_KEY] = "NURBS to Subdiv: " + note(r, mm_per_unit(bpy.context.scene))


class SURFCORE_OT_nurbs_to_subdiv(bpy.types.Operator):
    """NURBS to Subdiv: the picked surfaces as a subdivision cage with them as its limit surface: exact for even cubic surfaces, else
    fitted within the tolerance. Surfaces that touch along their edges become one cage"""
    bl_idname = "surfcore.nurbs_to_subdiv"
    bl_label = "NURBS to Subdiv"
    bl_options = {'REGISTER', 'UNDO'}
    explicit: BoolProperty(name="Explicit Control", default=False, description="The numbers of spans below for every surface; off: exact where "
                                                                               "possible, else as many as the tolerance needs")
    spans_u: IntProperty(name="Spans U", default=2, min=1, max=100, description="Alias: 2")
    spans_v: IntProperty(name="Spans V", default=2, min=1, max=100, description="Alias: 2")
    tolerance: FloatProperty(name="Tolerance", default=0.00001, min=1e-9, unit='LENGTH', precision=5,
                             description="Largest distance of the subdivision surface from the surfaces (0.01 mm)")
    max_gap: FloatProperty(name="Max Gap Tolerance", default=0.001, min=1e-9, unit='LENGTH', precision=5,
                           description="Edges nearer to each other than this are joined (Alias: 1)")
    short_edge: FloatProperty(name="Short Edge Tolerance", default=0.0003, min=1e-9, unit='LENGTH', precision=5,
                              description="Rows of the cage nearer to each other than this along an edge become one (Alias: 0.3)")
    smooth: BoolProperty(name="Smooth", default=True, description="Surfaces that meet tangent stay smooth there, sharp edges are creased; "
                                                                  "off: every joint is creased")
    border: BoolProperty(name="Exact Borders", default=True,
                         description="Where a surface is curved across its border, a hidden row of faces outside it keeps that; off: the "
                                     "cage ends at the border, with more rows for the same tolerance")
    show_deviation: BoolProperty(name="Show Deviation", default=False, description="A note at the place of the largest deviation of each cage")
    create_history: BoolProperty(name="Create History", default=True, description="The cage follows the surfaces, until it is changed by hand")
    auto_update: BoolProperty(name="Auto Update", default=True, description="Changed options rebuild at once; off: only when Update is pressed")
    update: BoolProperty(name="Update", default=False, options={'SKIP_SAVE'}, description="Apply the changed options (with Auto Update off)")
    sc_applied: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    HELD = (*OPTIONS, "show_deviation", "create_history")

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "explicit")
        for p in ("spans_u", "spans_v") if self.explicit else ("tolerance",):
            lay.prop(self, p)
        for p in ("max_gap", "short_edge", "smooth", "border", "show_deviation", "create_history"):
            lay.prop(self, p)
        row = lay.row()
        row.prop(self, "auto_update")
        if not self.auto_update:
            row.prop(self, "update", toggle=True)

    def execute(self, context):
        now, hold = {k: getattr(self, k) for k in self.HELD}, None
        if not self.auto_update and not self.update and self.sc_applied:
            try:
                hold = json.loads(self.sc_applied)
            except ValueError:
                hold = None
        for k, v in (hold or {}).items():
            if k in now:
                setattr(self, k, v)
        try:
            res = self._execute(context)
        finally:
            if hold:
                for k, v in now.items():
                    setattr(self, k, v)
        if not hold:
            self.sc_applied = json.dumps(now)
        self.update = False
        if hold:
            self.report({'INFO'}, "NURBS to Subdiv: options changed; press Update to apply them (Auto Update off)")
        return res

    def _execute(self, context):
        from . import REPORT_KEY, is_surface
        from .importing import TRIM_KEY
        from .nurbssubd import parts
        from .subdsurf import finish
        from .surftools import BUILD_KEY
        from .units import mm_per_unit
        obs = [o for o in context.selected_objects if is_surface(o) and not o.get("sc_display")]
        if not obs:
            self.report({'WARNING'}, "NURBS to Subdiv: pick surfaces first")
            return {'CANCELLED'}
        mm = mm_per_unit(context.scene)
        made, notes, over, bad = [], [], False, []
        for i, g in enumerate(parts([surface(o.name) for o in obs], self.max_gap, self.short_edge)):
            mine = [obs[j] for j in g]
            spec = {"tool": TOOL, "curves": [], "surfaces": [o.name for o in mine], "piece": i, **{k: getattr(self, k) for k in OPTIONS}}
            try:
                r = result(spec)
            except (ValueError, np.linalg.LinAlgError) as e:
                text = str(e)
                for j, o in enumerate(mine):                    # (the maths know the surfaces by number)
                    text = text.replace(f"surface {j}:", f"{o.name}:")
                bad.append(text if len(g) > 1 or mine[0].name in text else f"{mine[0].name}: {text}")
                continue
            ob = bpy.data.objects.new("subdiv", bpy.data.meshes.new("subdiv"))
            for c in mine[0].users_collection or [context.scene.collection]:
                c.objects.link(ob)
            _place(ob, r)
            r = fill(ob, r, spec)
            ob[REPORT_KEY] = "NURBS to Subdiv: " + note(r, mm)
            if self.create_history:
                ob[BUILD_KEY] = json.dumps(spec)
            if self.show_deviation and not (r["exact"] and not r.get("rounded")):
                from .measure import make_annotation
                size = float(np.ptp(r["V"], axis=0).max())
                make_annotation(context, r["where"].tolist(), (r["where"] + [0.0, 0.0, 0.1 * size]).tolist(), f"{r['deviation'] * mm:.4f}")
            made.append(ob)
            notes.append(note(r, mm))
            over |= r["over"]
        trimmed = [o.name for o in obs if TRIM_KEY in o]
        if made:
            finish(context, made)
        text = f"NURBS to Subdiv: {len(made)} cage(s): " + "; ".join(notes) if made else "NURBS to Subdiv"
        if trimmed and made:
            text += f"; trims are left out: the whole surface was converted ({', '.join(trimmed[:3])})"
        if bad:
            text += "; not converted: " + "; ".join(bad)
        self.report({'WARNING'} if over or bad or trimmed else {'INFO'}, text)
        return {'FINISHED'} if made else {'CANCELLED'}


def register():
    from .prompts import prepare
    bpy.utils.register_class(prepare(SURFCORE_OT_nurbs_to_subdiv))


def unregister():
    bpy.utils.unregister_class(SURFCORE_OT_nurbs_to_subdiv)
