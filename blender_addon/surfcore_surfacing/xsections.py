# SPDX-License-Identifier: GPL-3.0-or-later
"""Windows > Editors > Cross Section Editor: named groups of sections that stay on the model and follow it (Alias' public help page and
its stored defaults, alias_ref/ui; no result compared with Alias).

- Three groups across X, Y and Z every 100 mm are always there and cannot be deleted.
- New: Axis Increment (across X, Y, Z every Step; Auto Range: over the box of the objects, else from Start to End, Start = End gives one
  section), Axis Discrete X / Y / Z (a list of places), Picked Reference (the picked construction planes and plane section curves),
  Planar (Number of Planes, Step Size along the plane's +Z; Mirror Planes: on both sides, 3 planes give 5 sections), Radial (square to
  driving curves at places evenly spaced by length). A new group is applied to the picked surfaces and meshes, with All Objects on to
  every visible one.
- Apply: the active group to the picked objects. Clear: the sections away from the picked objects (none picked, or All Objects: from all);
  the groups stay. Delete: the group itself.
- Per group: shown or not, curvature combs with their Curvature Scale and Curvature Samples.
- Chain Select (Radial, Picked Reference; Alias' mo_radXSec_chain, mo_xsection_pick_chain, off): a picked curve brings the curves going on
  into it tangentially (Radial: one path over the run; Picked Reference: each plane of the run once). Not compared with Alias.
- Promote: the sections as curves of degree 1 within Tolerance of the objects (Alias' section data; Fit Curve makes smooth curves of
  them). Sort Sections: into the layers X_sections ... (as the tool Sort Sections); Merge Sections: pieces that touch in the same plane
  (Position tolerance) become one curve.
Sections are computed while drawing, kept per object and plane set, and computed again when the object changes.
The scene holds everything (scene.surfcore_xsec), so it is saved with the file. Defaults stored by Alias are in cm (as Dynamic
Section's, whose 1.0 is 10 mm in its window).
- Radial's driving curves are curves, curves on surface, surface edges (Pick > Edge, trim edges too) and isoparms (a surface: the drawn
  isoparm nearest to where it was clicked, its part inside the trim); edges and isoparms follow their surface. Chain Select looks at
  curves only.
- Store as Default: the group's settings (without the objects, planes and curves of this file) go into Surfcore's configuration folder and
  the group is in the editor of every file, until Delete > Selected or the check box is turned off; its later changes are stored too.
- Lock Curvature: the group keeps its Curvature Scale and Samples when the curvature combs' global Comb scale / Samples are moved; they
  go to every group that is not locked.
"""
import json
import os
import uuid

import bpy
import numpy as np
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty, PointerProperty, \
    StringProperty
from mathutils import Euler, Matrix, Vector

from . import dynsection

STATE = {"handle": None, "cuts": {}, "boxes": {}, "drawn": {}, "chains": {}, "paths": {}}        # kept results: per object (session uid)
_path_override = [None]                 # the stored default groups' file: tests write elsewhere
MOST = 2000                             # planes of a group at most (a step far too small for the model must not stop Blender)
KINDS = [("INCREMENT", "Axis Increment", "Across X, Y and Z every Step"),
         ("DISCRETE", "Axis Discrete", "Across one axis at the places of a list"),
         ("REFERENCE", "Picked Reference", "Where picked construction planes and plane sections cut the objects"),
         ("PLANAR", "Planar", "A plane, or several a Step Size apart"),
         ("RADIAL", "Radial", "Square to driving curves, evenly spaced along them")]


def settings(context=None):
    return (context or bpy.context).scene.surfcore_xsec


def _redraw(*_a):
    for win in bpy.context.window_manager.windows:
        for a in win.screen.areas:
            if a.type in {'VIEW_3D', 'TEXT_EDITOR'}:
                a.tag_redraw()


def _changed(_self, context):
    xs = getattr(getattr(context, "scene", None), "surfcore_xsec", None)
    if xs is not None and any(g.store_default for g in xs.groups) and not bpy.app.timers.is_registered(store_defaults):
        bpy.app.timers.register(store_defaults, first_interval=0.5)          # (once after a value was dragged)
    _redraw()


# --------------------------------------------------------------------------- Store as Default

LENGTHS = ("step_x", "step_y", "step_z", "start_x", "start_y", "start_z", "end_x", "end_y", "end_z", "step", "tx", "ty", "tz")
KEPT = ("name", "kind", "axis", "curvature", "use_x", "use_y", "use_z", "auto_range", "number", "mirror", "chain", "radial", "curv_scale",
        "curv_samples", "lock_curvature")


def _defaults_file():
    return _path_override[0] or os.path.join(bpy.utils.user_resource('CONFIG', path="surfcore", create=True), "cross_section_groups.json")


def stored_defaults():
    """{id: settings, lengths in metres} of the groups stored as default; None: the file cannot be read (nothing is changed then)."""
    try:
        with open(_defaults_file(), encoding="utf-8") as f:
            d = json.load(f)
        return {str(k): dict(v) for k, v in d.items()}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, AttributeError, TypeError) as e:
        print(f"surfcore: stored cross section groups: {e!r}")
        return None


def _settings_of(g):
    from .units import to_metres
    scene = g.id_data
    return {**{n: getattr(g, n) for n in KEPT}, **{n: to_metres(getattr(g, n), scene) for n in LENGTHS}, "rotate": list(g.rotate),
            "values": [to_metres(v.at, scene) for v in g.values]}


def store_defaults(gone=()):
    """Writes the open scene's groups with Store as Default into the file (`gone`: ids that go out of it); those of other files stay."""
    kept = stored_defaults()
    if kept is None:
        return None
    new = {k: v for k, v in kept.items() if k not in gone}
    for g in settings().groups:
        if g.store_default and g.default_id and g.default_id not in gone:
            new[g.default_id] = _settings_of(g)
    if new != kept:
        with open(_defaults_file(), "w", encoding="utf-8") as f:
            json.dump(new, f, indent=1)
    return None


def _store_changed(g, _context):
    if _filling[0]:
        return
    if g.store_default:
        g.default_id = g.default_id or uuid.uuid4().hex
        store_defaults()
    elif g.default_id:
        gone, g.default_id = g.default_id, ""
        store_defaults((gone,))


_filling = [False]


def add_defaults(xs):
    """The stored groups that this scene's editor does not have yet; a group whose default was deleted elsewhere is an ordinary one again."""
    kept = stored_defaults()
    if kept is None:
        return
    from .units import to_units
    scene, have = xs.id_data, {g.default_id for g in xs.groups if g.default_id}
    _filling[0] = True
    try:
        for g in xs.groups:
            if g.default_id and g.default_id not in kept:
                g.store_default, g.default_id = False, ""
        for key, d in kept.items():
            if key in have:
                continue
            name = _free_name(xs, str(d.get("name", "My XSections")))
            g = xs.groups.add()
            for n in KEPT:
                if n in d:
                    setattr(g, n, d[n])
            for n in LENGTHS:
                if n in d:
                    setattr(g, n, to_units(d[n], scene))
            g.rotate = d.get("rotate", (0.0, 0.0, 0.0))
            for v in d.get("values", []):
                g.values.add().at = to_units(v, scene)
            g.name, g.default_id, g.store_default = name, key, True
            STATE["drawn"].clear()
    finally:
        _filling[0] = False


def _free_name(xs, base):
    names, n = {x.name for x in xs.groups}, 1
    while (name := base if n == 1 else f"{base}#{n}") in names:
        n += 1
    return name


def global_combs(scene, name, value):
    """The curvature combs' global Comb scale / Samples was moved (Alias: they also apply to the combs on cross sections): the groups
    without Lock Curvature take it. Setting it to the value it had moves nothing."""
    xs = scene.surfcore_xsec
    if getattr(xs, "global_" + name) == value:
        return
    setattr(xs, "global_" + name, value)
    for g in xs.groups:
        if not g.lock_curvature:
            setattr(g, name, value)


# --------------------------------------------------------------------------- the planes of a group

def _axis_frame(i):
    """A rotation whose third column is the axis i."""
    e = [Vector([float(a == b) for a in range(3)]) for b in range(3)]
    return Matrix((e[(i + 1) % 3], e[(i + 2) % 3], e[i])).transposed()


def _alive(refs):
    scene = bpy.context.scene
    return [r.ob for r in refs if r.ob is not None and scene.objects.get(r.ob.name) == r.ob]


def objects_of(group):
    return [o for o in _alive(group.objects) if dynsection.can_cut(o)]


def box(obs):
    """The box around the objects (surfaces: their CVs)."""
    out = []
    for o in obs:
        b = STATE["boxes"].get(o.session_uid)
        if b is None:
            P = dynsection.hull_points(o)
            b = STATE["boxes"][o.session_uid] = (P.min(axis=0), P.max(axis=0))
        out.append(b)
    return np.min([b[0] for b in out], axis=0), np.max([b[1] for b in out], axis=0)


def places(lo, hi, step, start=None):
    """The places of an axis: multiples of the step within [lo, hi], or from `start` on."""
    if start is None:
        a, b = np.ceil(lo / step - 1e-9), np.floor(hi / step + 1e-9)
        return [float(i * step) for i in np.arange(a, min(b, a + MOST - 1) + 0.5)]
    n = int(np.floor(abs(hi - start) / step + 1e-6))
    return [start + float(np.copysign(i * step, hi - start)) for i in range(min(n, MOST - 1) + 1)]


def curve_plane(ob):
    """(a point, the normal) of the plane a curve lies in, or None."""
    from . import sc
    from .curveedit import world
    P = np.array(world(ob)[2], dtype=float)
    s = np.linalg.svd(P - P.mean(axis=0), compute_uv=False)
    if len(P) < 3 or not s[0] > 0 or s[1] < 1e-6 * s[0] or s[-1] > 1e-4 * s[0] and len(s) > 2:
        return None
    return sc.best_plane([tuple(map(float, p)) for p in P])


def _frame_of(n):
    return Vector(n).to_track_quat('Z', 'Y').to_matrix()


def path_order(curves):
    """[(curve, backwards)]: the curves end to end, from the first one on; those that do not join are left out."""
    left, out = list(curves), []
    size = max(float(np.ptp(np.array(c[2], dtype=float), axis=0).max()) for c in curves)

    def ends(c):
        return np.array(c[2][0], dtype=float), np.array(c[2][-1], dtype=float)
    out.append((left.pop(0), False))
    while left:
        head, tail = ends(out[0][0])[out[0][1]], ends(out[-1][0])[not out[-1][1]]
        for i, c in enumerate(left):
            a, b = ends(c)
            near = [np.linalg.norm(p - q) <= 1e-4 * size for p, q in ((tail, a), (tail, b), (head, b), (head, a))]
            if any(near):
                k = near.index(True)
                out.insert(len(out) if k < 2 else 0, (left.pop(i), k in (1, 3)))
                break
        else:
            break
    return out


def isoparm_text(ob, at):
    """The drawn isoparm of the surface nearest to the clicked point, as a driving curve of a group: "ISO", the constant direction,
    its place and the click's place along it as parts of the parameter ranges (it goes with the surface)."""
    from . import sc, surface_tuple
    from .curveedit import picked_isoparm
    S = surface_tuple(ob, world=True)
    crv, const, x = picked_isoparm(ob, at)
    dom = [(S[2 + c][S[c]], S[2 + c][-S[c] - 1]) for c in (0, 1)]
    a, b = dom if const == "U" else dom[::-1]
    t = float(sc.curve_closest(crv, tuple(map(float, at)))[0])
    return f"ISO {const} {(x - a[0]) / (a[1] - a[0]):.12g} {(t - b[0]) / (b[1] - b[0]):.12g}"


def isoparm_path(ob, text, S=None):
    """The isoparm of `isoparm_text` as a curve; on a trimmed surface the part inside the trim where it was clicked. S: another shape of
    the surface (world) to take it from."""
    from . import sc, surface_tuple
    from .curveedit import isoparm_curve
    from .isocurves import _inside_trim
    _iso, const, x, s = text.split()
    S = surface_tuple(ob, world=True) if S is None else S
    c = 0 if const == "U" else 1
    (a0, a1), (b0, b1) = ((S[2 + i][S[i]], S[2 + i][-S[i] - 1]) for i in (c, 1 - c))
    t = a0 + float(x) * (a1 - a0)
    crv = isoparm_curve(S, const, t)
    if "sc_trim" not in ob:
        return crv

    def inside(ps):
        q = b0 + np.clip(np.asarray(ps, dtype=float), 1e-7, 1.0 - 1e-7) * (b1 - b0)      # (a hair inside the surface's own edges)
        o = np.full(len(q), a0 + min(max(float(x), 1e-7), 1.0 - 1e-7) * (a1 - a0))
        return _inside_trim(ob, np.column_stack([o, q] if const == "U" else [q, o]))
    ps = np.linspace(0.0, 1.0, 1025)
    ok = inside(ps)
    if not ok.any():
        raise ValueError(f"the isoparm of {ob.name} is trimmed away")
    k = int(np.flatnonzero(ok)[np.argmin(np.abs(ps[ok] - float(s)))])
    ends = []
    for way in (-1, 1):
        i = k
        while 0 <= i + way < len(ps) and ok[i + way]:
            i += way
        if not 0 <= i + way < len(ps):
            ends.append(float(ps[i]))
            continue
        lo, hi = float(ps[i]), float(ps[i + way])               # inside, outside
        for _n in range(45):
            m = 0.5 * (lo + hi)
            lo, hi = (m, hi) if inside([m])[0] else (lo, m)
        ends.append(lo)
    a, b = ends
    if b < 1.0:
        crv = sc.curve_split(crv, b)[0]
    return sc.curve_split(crv, a / b)[1] if a > 0.0 else crv


def driving(group):
    """Radial's driving curves (CurveT, world): curves, surface edges and isoparms, the first one picked first."""
    from .curveedit import world
    from .trimedge import curve
    refs = [r for r in group.refs if _alive([r])]
    curves = [world(o) for o in chained(group, [r.ob for r in refs if not r.edge])]
    lines = []
    for r in refs:
        if r.edge:
            key = (r.ob.session_uid, r.edge)
            if key not in STATE["paths"]:
                try:
                    STATE["paths"][key] = isoparm_path(r.ob, r.edge) if r.edge.startswith("ISO") else curve(r.ob.name, r.edge)
                except ValueError as e:                          # (trimmed away)
                    print(f"surfcore: driving curve of {group.name!r}: {e}")
                    STATE["paths"][key] = None
            if STATE["paths"][key] is not None:
                lines.append(STATE["paths"][key])
    return lines + curves if refs and refs[0].edge else curves + lines


def radial_planes(curves, number):
    """Planes square to the path at `number` places evenly spaced by length, its ends included (one place: its start)."""
    from . import sc
    from .measure import arc_length, param_at_length
    path = path_order(curves)
    L = [arc_length(c) for c, _b in path]
    at = np.concatenate([[0.0], np.cumsum(L)])
    out = []
    for s in np.linspace(0.0, at[-1], number) if number > 1 else [0.0]:
        i = min(int(np.searchsorted(at, s, side="right")) - 1, len(path) - 1)
        c, back = path[i]
        p, d = sc.curve_eval(c, param_at_length(c, (L[i] - (s - at[i])) if back else s - at[i]), 1)[:2]
        if Vector(d).length > 0.0:
            out.append((Vector(p), _frame_of(Vector(d) * (-1.0 if back else 1.0))))
    return out


def chained(group, obs):
    """Chain Select (Alias' mo_radXSec_chain / mo_xsection_pick_chain, not compared with Alias): the picked curves with every visible
    curve going on into them tangentially (curveedit.chain_runs, 1 degree), in run order; kept until something changes."""
    from .curveedit import chain_runs
    from .curves import is_sc_curve
    if not group.chain:
        return obs
    key = tuple(o.name for o in obs)
    hit = STATE["chains"].get(group.as_pointer())
    if hit is None or hit[0] != key:
        curves = [o for o in obs if is_sc_curve(o)]
        out = [o for o in obs if not is_sc_curve(o)]
        out += [x for run, _closed in chain_runs(bpy.context, curves) for x, _r in run] if curves else []
        hit = STATE["chains"][group.as_pointer()] = (key, [o.name for o in out])
    scene = bpy.context.scene
    return [o for n in hit[1] for o in [scene.objects.get(n)] if o is not None]


def planes(group, obs=None):
    """[(origin, rotation)] of the group's section planes, the normal the rotation's third column."""
    obs = objects_of(group) if obs is None else obs
    out = []
    if group.kind == "INCREMENT":
        if not obs and group.auto_range:
            return []
        lo, hi = box(obs) if group.auto_range else (None, None)
        for i, a in enumerate("xyz"):
            if getattr(group, "use_" + a):
                step = getattr(group, "step_" + a)
                at = places(lo[i], hi[i], step) if group.auto_range else \
                    places(None, getattr(group, "end_" + a), step, getattr(group, "start_" + a))
                out += [(_axis_frame(i).col[2] * x, _axis_frame(i)) for x in at]
    elif group.kind == "DISCRETE":
        R = _axis_frame("XYZ".index(group.axis))
        out = [(R.col[2] * v.at, R) for v in group.values]
    elif group.kind == "REFERENCE":
        seen = set()
        for o in chained(group, _alive(group.refs)):
            if o.get("sc_construction") == "PLANE":
                M = o.matrix_world.normalized()
                out.append((M.translation.copy(), M.to_3x3()))
            else:
                pl = curve_plane(o)
                if pl is None:
                    continue
                n = Vector(pl[1]).normalized()
                n = -n if max(n, key=abs) < 0 else n
                k = tuple(round(float(x), 6) for x in (*n, n.dot(Vector(pl[0]))))
                if group.chain and k in seen:              # (a chain in one plane: that plane once)
                    continue
                seen.add(k)
                out.append((Vector(pl[0]), _frame_of(pl[1])))
    elif group.kind == "PLANAR":
        ref = _alive(group.refs)
        if ref:
            M = ref[0].matrix_world.normalized()
            o, R = M.translation.copy(), M.to_3x3()
        else:
            o, R = Vector((group.tx, group.ty, group.tz)), Euler(tuple(group.rotate), 'XYZ').to_matrix()
        ks = range(-group.number + 1 if group.mirror else 0, group.number)
        out = [(o + R.col[2] * (group.step * k), R) for k in ks]
    elif group.kind == "RADIAL":
        curves = driving(group)
        out = radial_planes(curves, group.radial) if curves else []
    return out[:3 * MOST]


def _planes_key(pl):
    return tuple(tuple(round(float(x), 12) for x in (*o, *R.col[2])) for o, R in pl)


def sections(group, obs=None, pl=None):
    """[(object name, plane index, world points)] of a group, from what is kept where the object and the planes are as before."""
    obs = objects_of(group) if obs is None else obs
    pl = planes(group) if pl is None else pl
    key, out = _planes_key(pl), []
    for o in obs:
        kept = STATE["cuts"].setdefault(o.session_uid, {})
        if key not in kept:
            if len(kept) > 8:                                    # (a value being dragged)
                kept.clear()
            try:
                kept[key] = dynsection.cut(o, pl)
            except (ValueError, RuntimeError, KeyError) as e:
                print(f"surfcore: sections of {o.name!r}: {e!r}")
                kept[key] = []
        out += [(o.name, k, pts) for k, pts in kept[key]]
    return out


def invalidate(names=None):
    """Objects changed or moved (None: everything anew)."""
    STATE["chains"].clear()
    if names is None:
        for k in ("cuts", "boxes", "drawn", "paths"):
            STATE[k].clear()
        return
    if STATE["cuts"] or STATE["boxes"] or STATE["drawn"] or STATE["paths"]:
        for n in names:
            o = bpy.data.objects.get(n)
            if o is not None:
                STATE["cuts"].pop(o.session_uid, None)
                STATE["boxes"].pop(o.session_uid, None)
                for key in [q for q in STATE["paths"] if q[0] == o.session_uid]:
                    del STATE["paths"][key]
        STATE["drawn"].clear()


# --------------------------------------------------------------------------- drawing

def picture(group):
    """(section lines, comb lines) of a group's visible objects as point pairs, from what is kept where nothing changed."""
    obs = [o for o in objects_of(group) if o.visible_get()]
    pl = planes(group)
    key = (_planes_key(pl), tuple(o.session_uid for o in obs), group.curvature, group.curv_samples, group.curv_scale)
    at = group.as_pointer()
    hit = STATE["drawn"].get(at)
    if hit is None or hit[0] != key:
        secs = sections(group, obs, pl)
        lines = [p for _n, _k, pts in secs for q in zip(pts[:-1], pts[1:]) for p in q]
        combs = dynsection.comb_lines(secs, pl, group.curv_samples, group.curv_scale) if group.curvature else []
        hit = STATE["drawn"][at] = (key, lines, combs)
    return hit[1], hit[2]


def _draw():
    xs = getattr(bpy.context.scene, "surfcore_xsec", None)
    if xs is None:
        return
    show = [g for g in xs.groups if g.on and len(g.objects)]
    if not show:
        return
    import gpu
    from gpu_extras.batch import batch_for_shader
    shader = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    gpu.state.depth_test_set('NONE')
    gpu.state.blend_set('ALPHA')
    shader.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
    for g in show:
        try:
            lines, combs = picture(g)
        except Exception as e:                       # never break drawing
            print(f"surfcore: cross sections {g.name!r}: {e!r}")
            continue
        colour = dynsection.CURVATURE_COLOR if g.curvature else dynsection.SECTION_COLOR
        for coords, width in ((lines, 1.5), (combs, 1.0)):
            if coords:
                shader.uniform_float("lineWidth", width)
                shader.uniform_float("color", colour)
                batch_for_shader(shader, 'LINES', {"pos": coords}).draw(shader)
    gpu.state.blend_set('NONE')


# --------------------------------------------------------------------------- the groups

def ensure_presets(xs):
    """Alias' three groups across X, Y and Z every 100 mm, then the groups stored as default."""
    if any(g.preset for g in xs.groups):
        add_defaults(xs)
        return
    for i, a in enumerate("xyz"):
        g = xs.groups.add()
        g.name, g.kind, g.preset = f"{a.upper()} axis aligned 100.00 mm", "INCREMENT", True
        for b in "xyz":
            setattr(g, "use_" + b, a == b)
        xs.groups.move(len(xs.groups) - 1, i)
    add_defaults(xs)
    STATE["drawn"].clear()


def add_refs(refs, obs):
    """obs: objects, or (surface, edge or isoparm)."""
    have = {(r.ob, r.edge) for r in refs}
    for o in obs:
        o, e = o if isinstance(o, tuple) else (o, "")
        if (o, e) not in have:
            r = refs.add()
            r.ob, r.edge = o, e


def targets(context, xs):
    """The objects Apply and New work on: the picked surfaces and meshes, with All Objects every visible one."""
    if xs.all_objects:
        return [o for o in context.visible_objects if dynsection.can_cut(o)]
    return dynsection.picked(context)


def references(context, kind, isoparms=False):
    """The picked objects a group of this kind takes as its planes or driving curves; surface edges as (surface, edge). isoparms: with no
    curve or edge picked, the surfaces' isoparms where they were clicked."""
    from .curves import is_sc_curve
    from .edges import edge_key, picked
    from .surftools import _pick_order, _pick_where
    order = {n: i for i, n in enumerate(_pick_order)}
    obs = sorted(context.selected_objects, key=lambda o: order.get(o.name, -1))
    pl = [o for o in obs if o.get("sc_construction") == "PLANE"]
    curves = [o for o in obs if is_sc_curve(o)]
    if kind == "RADIAL":
        from . import is_surface
        rows = [(order.get(o.name, -1), o) for o in curves]
        rows += [(order.get(edge_key(e), -1), (context.scene.objects[e[0]], e[1])) for e in picked(context.scene) if e[0] in context.scene.objects]
        if not rows and isoparms:
            rows = [(0, (o, isoparm_text(o, _pick_where[o.name]))) for o in obs if is_surface(o) and o.name in _pick_where]
        return [o for _i, o in sorted(rows, key=lambda r: r[0])]
    return {"REFERENCE": pl + [o for o in curves if curve_plane(o) is not None], "PLANAR": pl[:1]}.get(kind, [])


# (alias_check/CROSS_SECTIONS_2027.md)
NAMES = {"INCREMENT": "Axis Group", "DISCRETE": "{} Group", "REFERENCE": "Picked Reference Group", "PLANAR": "Planar Group", "RADIAL": "Radial Group"}


def new_group(context, kind, axis="X"):
    """A group of sections, applied to the picked objects (All Objects: to every visible one)."""
    xs = settings(context)
    ensure_presets(xs)
    obs = targets(context, xs)
    name = _free_name(xs, NAMES[kind].format(axis))
    g = xs.groups.add()
    g.name, g.kind, g.axis = name, kind, axis
    add_refs(g.objects, obs)
    add_refs(g.refs, references(context, kind))
    if kind == "PLANAR" and not len(g.refs) and obs:
        g.tx, g.ty, g.tz = map(float, dynsection.cv_centre(obs))
    xs.index = len(xs.groups) - 1
    STATE["drawn"].clear()                                   # (the groups may have moved in memory)
    return g


class SURFCORE_OT_cross_section_editor(bpy.types.Operator):
    """Cross Section Editor (Alias: Windows > Editors): named groups of sections on surfaces and meshes; they stay and follow the model.
    Opens and closes the editor; the sections stay"""
    bl_idname = "surfcore.cross_section_editor"
    bl_label = "Cross Section Editor"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        xs = settings(context)
        ensure_presets(xs)
        xs.shown = not xs.shown
        _redraw()
        return {'FINISHED'}


class SURFCORE_OT_xsec_new(bpy.types.Operator):
    """Makes a group of sections and applies it to the picked surfaces and meshes (All Objects: to every visible one)"""
    bl_idname = "surfcore.xsec_new"
    bl_label = "New Cross Sections"
    bl_options = {'UNDO', 'INTERNAL'}
    kind: EnumProperty(items=KINDS)
    axis: EnumProperty(items=[(a, a, "") for a in "XYZ"])

    def execute(self, context):
        g = new_group(context, self.kind, self.axis)
        need = {"REFERENCE": "pick construction planes or plane section curves, then Set References",
                "RADIAL": "pick the driving curves (curves, surface edges; a surface: its isoparm where it is clicked), then Set References"}.get(self.kind)
        if need and not len(g.refs):
            self.report({'INFO'}, f"{g.name}: {need}")
        elif not len(g.objects):
            self.report({'INFO'}, f"{g.name}: pick surfaces or meshes, then Apply")
        _redraw()
        return {'FINISHED'}


class SURFCORE_OT_xsec_delete(bpy.types.Operator):
    """Deletes the active group of sections, or all groups; those across X, Y and Z stay, All leaves those stored as default too"""
    bl_idname = "surfcore.xsec_delete"
    bl_label = "Delete Cross Sections"
    bl_options = {'UNDO', 'INTERNAL'}
    every: BoolProperty(name="All", options={'SKIP_SAVE'})

    def execute(self, context):
        xs = settings(context)
        gone = [i for i, g in enumerate(xs.groups) if not g.preset and (self.every and not g.store_default or i == xs.index and not self.every)]
        if not gone:
            self.report({'INFO'}, "Cross Section Editor: the groups across X, Y and Z cannot be deleted" + (
                ", those stored as default only one by one" if self.every else ""))
            return {'CANCELLED'}
        ids = tuple(xs.groups[i].default_id for i in gone if xs.groups[i].default_id)
        if ids:
            store_defaults(ids)                              # Alias: a default group stays until it is deleted
        for i in reversed(gone):
            xs.groups.remove(i)
        xs.index = min(xs.index, len(xs.groups) - 1)
        STATE["drawn"].clear()
        _redraw()
        return {'FINISHED'}


class SURFCORE_OT_xsec_apply(bpy.types.Operator):
    """Apply: puts the active group's sections on the picked surfaces and meshes too (All Objects: on every visible one)"""
    bl_idname = "surfcore.xsec_apply"
    bl_label = "Apply"
    bl_options = {'UNDO', 'INTERNAL'}

    def execute(self, context):
        xs = settings(context)
        obs = targets(context, xs)
        if not 0 <= xs.index < len(xs.groups) or not obs:
            self.report({'INFO'}, "Cross Section Editor: pick surfaces or meshes (or turn All Objects on), then Apply")
            return {'CANCELLED'}
        g = xs.groups[xs.index]
        add_refs(g.objects, obs)
        g.on = True
        n = len({(a, k) for a, k, _p in sections(g)})
        self.report({'INFO'}, f"{g.name}: {n} section(s) on {len(objects_of(g))} object(s)")
        _redraw()
        return {'FINISHED'}


class SURFCORE_OT_xsec_clear(bpy.types.Operator):
    """Clear: takes the sections of all groups away from the picked objects (nothing picked, or All Objects: from all). The groups stay"""
    bl_idname = "surfcore.xsec_clear"
    bl_label = "Clear"
    bl_options = {'UNDO', 'INTERNAL'}

    def execute(self, context):
        xs = settings(context)
        obs = [] if xs.all_objects else dynsection.picked(context)
        for g in xs.groups:
            for i in reversed(range(len(g.objects))):
                if not obs or g.objects[i].ob in obs or g.objects[i].ob is None:
                    g.objects.remove(i)
        STATE["drawn"].clear()
        _redraw()
        return {'FINISHED'}


class SURFCORE_OT_xsec_value(bpy.types.Operator):
    """Adds the Section Location to the list, or deletes the selected one from it"""
    bl_idname = "surfcore.xsec_value"
    bl_label = "Section Location"
    bl_options = {'UNDO', 'INTERNAL'}
    delete: BoolProperty(options={'SKIP_SAVE'})

    def execute(self, context):
        xs = settings(context)
        if not 0 <= xs.index < len(xs.groups):
            return {'CANCELLED'}
        g = xs.groups[xs.index]
        if self.delete:
            if not 0 <= g.value_index < len(g.values):
                return {'CANCELLED'}
            g.values.remove(g.value_index)
            g.value_index = min(g.value_index, len(g.values) - 1)
        else:
            g.values.add().at = g.location
            g.value_index, g.location = len(g.values) - 1, 0.0               # Alias: the field goes back to 0
        _redraw()
        return {'FINISHED'}


class SURFCORE_OT_xsec_refs(bpy.types.Operator):
    """Takes the picked construction planes, plane section curves or driving curves for the active group. Radial: curves, curves on
    surface, surface edges (Pick > Edge), or, with none of them picked, the surfaces' isoparms where they were clicked"""
    bl_idname = "surfcore.xsec_refs"
    bl_label = "Set References"
    bl_options = {'UNDO', 'INTERNAL'}

    def execute(self, context):
        xs = settings(context)
        g = xs.groups[xs.index] if 0 <= xs.index < len(xs.groups) else None
        obs = references(context, g.kind, True) if g is not None else []
        if not obs and (g is None or g.kind != "PLANAR"):
            self.report({'INFO'}, "Cross Section Editor: pick the " + ("driving curves" if g is not None and g.kind == "RADIAL" else
                                                                      "construction planes or plane section curves") + " first")
            return {'CANCELLED'}
        g.refs.clear()
        add_refs(g.refs, obs)
        isos = [f"{o[0].name} {o[1].split()[1]} {float(o[1].split()[2]):.3g}" for o in obs if isinstance(o, tuple) and o[1].startswith("ISO")]
        if isos:
            self.report({'INFO'}, f"{g.name}: driven by the isoparm of {', '.join(isos)}")
        _redraw()
        return {'FINISHED'}


# --------------------------------------------------------------------------- Promote

def chords(crv, tol):
    """Points along a curve of cubic pieces (dynsection.section_curve) with chords within tol of it."""
    C = np.array(crv[2], dtype=float)
    out = [C[0]]
    for i in range(0, len(C) - 1, 3):
        a, b, c, d = C[i:i + 4]
        bend = 6.0 * max(np.linalg.norm(a - 2 * b + c), np.linalg.norm(b - 2 * c + d))
        t = np.linspace(0.0, 1.0, max(1, int(np.ceil(np.sqrt(bend / (8.0 * tol))))) + 1)[1:, None]
        out += list((1 - t) ** 3 * a + 3 * t * (1 - t) ** 2 * b + 3 * t * t * (1 - t) * c + t ** 3 * d)
    return np.array(out)


def thin(P, tol):
    """The points of a polyline that are needed to stay within tol of it (Douglas-Peucker)."""
    keep = np.zeros(len(P), dtype=bool)
    keep[[0, -1]] = True
    todo = [(0, len(P) - 1)]
    while todo:
        a, b = todo.pop()
        if b - a < 2:
            continue
        d, Q = P[b] - P[a], P[a + 1:b] - P[a]
        L = float(d @ d)
        t = np.clip(Q @ d / L, 0.0, 1.0)[:, None] if L > 0.0 else 0.0
        far = np.linalg.norm(Q - t * d, axis=1)
        i = int(np.argmax(far))
        if far[i] > tol:
            keep[a + 1 + i] = True
            todo += [(a, a + 1 + i), (a + 1 + i, b)]
    return P[keep]


def merged(lines, gap):
    """Polylines whose ends meet within gap joined into one."""
    out, left = [], [np.asarray(p, dtype=float) for p in lines]
    while left:
        cur, grown = left.pop(0), True
        while grown and np.linalg.norm(cur[0] - cur[-1]) > gap:
            grown = False
            for i, q in enumerate(left):
                for end, a, b in ((1, q, 0), (1, q[::-1], 0), (0, q, -1), (0, q[::-1], -1)):
                    if np.linalg.norm((cur[-1] if end else cur[0]) - a[b]) <= gap:
                        cur = np.vstack([cur, a[1:]]) if end else np.vstack([a[:-1], cur])
                        left.pop(i)
                        grown = True
                        break
                if grown:
                    break
        out.append(cur)
    return out


def halved(S, o, n, pts, tol):
    """A surface's section as Alias' section data: halved, by the surface parameter that runs along it, until each chord lies within
    tol / 2 of the section. None where neither parameter runs one way (a closed section, one that turns back)."""
    sc = dynsection._sc()
    uv = np.array([sc.surface_closest(S, tuple(map(float, p)))[:2] for p in pts], dtype=float)
    size = np.array([S[2][-S[0] - 1] - S[2][S[0]], S[3][-S[1] - 1] - S[3][S[1]]])
    runs = np.abs(uv[-1] - uv[0]) / size
    for a in np.argsort(-runs):
        d = np.diff(uv[:, a]) * np.sign(uv[-1, a] - uv[0, a])
        if runs[a] > 1e-6 and (d > -1e-9 * size[a]).all():     # (a point may come twice)
            break
    else:
        return None
    along, across = uv[:, a], uv[:, 1 - a]
    if along[0] > along[-1]:
        along, across, pts = along[::-1], across[::-1], pts[::-1]
    lo = np.array([S[2][S[0]], S[3][S[1]]])[1 - a]
    ends = [np.asarray(pts[0], dtype=float), np.asarray(pts[-1], dtype=float)]

    def at(t):
        """The section where the running parameter is t: the other one by the secant rule."""
        def f(w):
            q = np.array(sc.surface_eval(S, [(t, w) if a == 0 else (w, t)])[0][0], dtype=float)
            return q, float((q - o) @ n)
        w0 = float(np.interp(t, along, across))
        h = 1e-4 * size[1 - a]
        w1 = w0 + (h if w0 + h <= lo + size[1 - a] else -h)
        (q0, f0), (q1, f1) = f(w0), f(w1)
        for _ in range(30):
            if abs(f0) < 1e-12 * (1.0 + np.linalg.norm(q0)) or f1 == f0:
                break
            w = min(max(w0 - f0 * (w1 - w0) / (f1 - f0), lo), lo + size[1 - a])
            w1, q1, f1 = w0, q0, f0
            w0 = w
            q0, f0 = f(w)
        if abs(f0) > 1e-3 * tol:
            raise ValueError("no section there")
        return q0

    def far(p, q, m):
        d = q - p
        return float(np.linalg.norm(m - p - d * min(max(float((m - p) @ d) / max(float(d @ d), 1e-300), 0.0), 1.0)))

    out = [ends[0]]

    def go(t0, p0, t1, p1, depth):
        tm = 0.5 * (t0 + t1)
        m = at(tm)
        if depth < 12 and max(far(p0, p1, x) for x in (m, at(0.5 * (t0 + tm)), at(0.5 * (tm + t1)))) > 0.5 * tol:
            go(t0, p0, tm, m, depth + 1)
            go(tm, m, t1, p1, depth + 1)
        else:
            out.append(p1)

    go(along[0], ends[0], along[-1], ends[1], 0)
    return np.array(out)


def promote_nurbs(context, group, tol, sort=True):
    """The group's sections as curves of degree 3 (cubic pieces, their middles within tol), one for each piece of each surface: Alias
    does not merge these. A mesh's sections are polylines, they stay of degree 1."""
    from . import is_surface
    from .diagnose import face_of
    pl, faces, rows = planes(group), {}, []
    for name, k, pts in sections(group):
        ob = bpy.data.objects[name]
        if not is_surface(ob):
            rows.append((k, dynsection.polyline_curve(pts)))
            continue
        if name not in faces:
            faces[name] = face_of(ob)[0]
        o, n = np.array(pl[k][0]), np.array(pl[k][1].col[2])
        crv = None
        # from its ends alone where that follows the section (few pieces), else through more of its points
        for few in ([pts[0], pts[-1]], [pts[i] for i in np.unique(np.linspace(0, len(pts) - 1, 5).astype(int))], pts):
            try:
                c = dynsection.section_curve(faces[name], o, n, few, tol)
            except (ValueError, RuntimeError):
                continue
            if few is pts or _follows(c, pts, tol):
                crv = c
                break
        if crv is not None:
            rows.append((k, crv))
    return _build(context, [c for _k, c in sorted(rows, key=lambda r: r[0])], sort)


def _follows(crv, pts, tol):
    """Whether a curve lies within tol of all the points."""
    from . import sc
    P = np.array([sc.curve_eval(crv, float(t), 0)[0] for t in np.linspace(crv[1][0], crv[1][-1], 257)], dtype=float)
    A, d = P[:-1], np.diff(P, axis=0)
    dd = np.maximum((d * d).sum(1), 1e-300)
    for q in np.asarray(pts, dtype=float):
        t = np.clip(((q - A) * d).sum(1) / dd, 0.0, 1.0)[:, None]
        if np.linalg.norm(q - A - t * d, axis=1).min() > tol:
            return False
    return True


def _build(context, curves, sort):
    """The promoted curves in a group xsec_group (Alias: one for each run), with sort in the section layers."""
    from .curveedit import new_curve, sort_sections
    from .groups import alias_name
    from .importing import _parent, new_group
    if not curves:
        return []
    g = new_group(context, alias_name("xsec_group"))
    made = []
    for c in curves:
        ob = new_curve(context, alias_name("xsec"), c)
        _parent(ob, g)
        made.append(ob)
    if sort:
        sort_sections(context, made)
    return made


def promote(context, group, tol, sort=True, merge=True):
    """The group's sections as curves of degree 1 within tol of them (Alias: Section Data). Returns the curve objects."""
    from . import is_surface
    from .diagnose import face_of
    pl, faces, by_plane = planes(group), {}, {}
    for name, k, pts in sections(group):
        P = np.array(pts, dtype=float)
        ob = bpy.data.objects[name]
        if is_surface(ob):
            if name not in faces:
                faces[name] = face_of(ob)[0]
            o, n = np.array(pl[k][0]), np.array(pl[k][1].col[2])
            try:
                H = halved(faces[name], o, n, pts, tol)
            except (ValueError, RuntimeError):
                H = None
            if H is not None:
                by_plane.setdefault(k, []).append((H, True))
                continue
            try:
                P = chords(dynsection.section_curve(faces[name], o, n, pts, 0.2 * tol), 0.4 * tol)
            except (ValueError, RuntimeError):
                continue
        by_plane.setdefault(k, []).append((thin(P, 0.4 * tol), False))
    out = []
    for k in sorted(by_plane):
        lines = [P for P, _exact in by_plane[k]]
        for P in merged(lines, context.scene.surfcore_tol_position) if merge else lines:
            if not all(exact for _P, exact in by_plane[k]):
                P = thin(P, 0.4 * tol)
            if len(P) >= 2 and np.linalg.norm(np.diff(P, axis=0), axis=1).sum() > 0.0:
                out.append(dynsection.polyline_curve(P))
    return _build(context, out, sort)


class SURFCORE_OT_xsec_promote(bpy.types.Operator):
    """Promote (Cross Section Editor, Tools): the sections of the active group as curves, in a group xsec_group: section data (degree 1) or
    NURBS (degree 3)"""
    bl_idname = "surfcore.xsec_promote"
    bl_label = "Promote"
    bl_options = {'REGISTER', 'UNDO'}
    kind: EnumProperty(name="Sections Type", default="DATA", description="Alias: Section Data",
                       items=[("DATA", "Section Data", "Curves of degree 1; Fit Curve makes smooth curves of them"),
                              ("NURBS", "NURBS", "Curves of degree 3, one for each piece of each surface (not merged)")])
    sort: BoolProperty(name="Sort Sections", default=True,
                       description="Alias: on. Into the layers X_sections, Y_sections, Z_sections and Other_sections")
    merge: BoolProperty(name="Merge Sections", default=True,
                        description="Alias: on. Pieces that meet in the same plane (Position tolerance) become one curve")
    tolerance: FloatProperty(name="Tolerance", default=0.0001, min=1e-8, unit='LENGTH', precision=4,
                             description="Alias: 0.1 mm. How far the curves may lie from the sections")

    def draw(self, _context):
        col = self.layout.column()
        col.use_property_split = True
        col.prop(self, "kind", expand=True)
        col.prop(self, "sort")
        row = col.row()
        row.active = self.kind == "DATA"
        row.prop(self, "merge")
        col.prop(self, "tolerance")

    def execute(self, context):
        xs = settings(context)
        g = xs.groups[xs.index] if 0 <= xs.index < len(xs.groups) else None
        made = [] if g is None else promote_nurbs(context, g, 0.01 * self.tolerance, self.sort) if self.kind == "NURBS" else \
            promote(context, g, self.tolerance, self.sort, self.merge)
        if not made:
            self.report({'INFO'}, "Promote: the active group has no sections; pick surfaces or meshes and Apply it")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Promote: {len(made)} section curve(s) from {g.name}")
        return {'FINISHED'}


# --------------------------------------------------------------------------- the editor

class SURFCORE_MT_xsec_new(bpy.types.Menu):
    bl_idname = "SURFCORE_MT_xsec_new"
    bl_label = "New"

    def draw(self, _context):
        for kind, name, _d in KINDS:
            if kind == "DISCRETE":
                for a in "XYZ":
                    op = self.layout.operator("surfcore.xsec_new", text=f"{name} {a}")
                    op.kind, op.axis = kind, a
            else:
                self.layout.operator("surfcore.xsec_new", text=name).kind = kind


class SURFCORE_MT_xsec_delete(bpy.types.Menu):
    bl_idname = "SURFCORE_MT_xsec_delete"
    bl_label = "Delete"

    def draw(self, _context):
        self.layout.operator("surfcore.xsec_delete", text="Selected").every = False
        self.layout.operator("surfcore.xsec_delete", text="All").every = True


class SURFCORE_MT_xsec_tools(bpy.types.Menu):
    bl_idname = "SURFCORE_MT_xsec_tools"
    bl_label = "Tools"

    def draw(self, _context):
        self.layout.operator("surfcore.xsec_promote")
        self.layout.operator("surfcore.dynamic_section")


class SURFCORE_UL_xsec_groups(bpy.types.UIList):
    def draw_item(self, _context, layout, _data, item, _icon, _active_data, _active_prop, _index=0):
        row = layout.row(align=True)
        row.prop(item, "on", text="", emboss=False, icon='HIDE_OFF' if item.on else 'HIDE_ON')
        row.prop(item, "name", text="", emboss=False)
        row.label(text=f"{len(item.objects)} obj.")
        row.prop(item, "curvature", text="", icon='FCURVE')


class SURFCORE_UL_xsec_values(bpy.types.UIList):
    def draw_item(self, _context, layout, _data, item, _icon, _active_data, _active_prop, _index=0):
        layout.prop(item, "at", text="", emboss=False)


def draw_control(layout, context):
    """The Cross Section Editor, at the top of the Surfacing sidebar while it is open."""
    xs = getattr(context.scene, "surfcore_xsec", None)
    if xs is None or not xs.shown:
        return
    b = layout.box()
    head = b.row()
    head.label(text="Cross Section Editor", icon='MOD_ARRAY')
    head.operator("surfcore.cross_section_editor", text="", icon='X', emboss=False)
    row = b.row(align=True)
    for m in ("new", "delete", "tools"):
        row.menu("SURFCORE_MT_xsec_" + m)
    b.template_list("SURFCORE_UL_xsec_groups", "", xs, "groups", xs, "index", rows=4)
    row = b.row(align=True)
    row.operator("surfcore.xsec_apply")
    row.operator("surfcore.xsec_clear")
    b.prop(xs, "all_objects")
    if not 0 <= xs.index < len(xs.groups):
        return
    g = xs.groups[xs.index]
    col = b.column(align=True)
    col.label(text=dict((k, n) for k, n, _d in KINDS)[g.kind] + (f" {g.axis}" if g.kind == "DISCRETE" else ""))
    if g.kind == "INCREMENT":
        for a in "xyz":
            row = col.row(align=True)
            row.prop(g, "use_" + a, toggle=True)
            sub = row.row(align=True)
            sub.active = getattr(g, "use_" + a)
            sub.prop(g, "step_" + a, text="Step")
        col.prop(g, "auto_range")
        if not g.auto_range:
            for a in "xyz":
                if getattr(g, "use_" + a):
                    row = col.row(align=True)
                    row.prop(g, "start_" + a, text=f"{a.upper()} Start")
                    row.prop(g, "end_" + a, text="End")
    elif g.kind == "DISCRETE":
        row = col.row(align=True)
        row.prop(g, "location")
        row.operator("surfcore.xsec_value", text="", icon='ADD').delete = False
        col.template_list("SURFCORE_UL_xsec_values", "", g, "values", g, "value_index", rows=3)
        col.operator("surfcore.xsec_value", text="Delete").delete = True
    else:
        n = len(_alive(g.refs))
        if g.kind == "PLANAR":
            col.prop(g, "number")
            col.prop(g, "step")
            col.prop(g, "mirror")
            if n:
                col.label(text=f"Plane: {_alive(g.refs)[0].name}")
            else:
                for a in "xyz":
                    col.prop(g, "t" + a)
                for i, a in enumerate("XYZ"):
                    col.prop(g, "rotate", index=i, text=f"Rotate {a}")
        else:
            if g.kind == "RADIAL":
                col.prop(g, "radial")
            if g.kind == "RADIAL" or g.chain:                    # (Alias: Radial only)
                col.prop(g, "chain")
            col.label(text=f"{'Driving curves' if g.kind == 'RADIAL' else 'Number of References'}: {n}")
        col.operator("surfcore.xsec_refs", text="Use Picked Plane" if g.kind == "PLANAR" else "Set References")
    if not g.preset:
        b.prop(g, "store_default")
    if g.curvature:
        col = b.column(align=True)
        col.prop(g, "lock_curvature")
        col.prop(g, "curv_scale")
        col.prop(g, "curv_samples")


# --------------------------------------------------------------------------- data

class SurfcoreXsecRef(bpy.types.PropertyGroup):
    ob: PointerProperty(type=bpy.types.Object)
    edge: StringProperty()                  # a surface's edge ("U0" .., "T..") or isoparm ("ISO U 0.5 0.3"); empty: the object itself


class SurfcoreXsecValue(bpy.types.PropertyGroup):
    from .units import real_length_property as _rl
    at: _rl("sc_at", 0.0, name="Section Location", update=_changed, description="Where the section lies on the axis")
    del _rl


def _axis_prop(key, metres, name, text, **kw):
    from .units import real_length_property
    return real_length_property(key, metres, name=name, description=text, update=_changed, **kw)


class SurfcoreXsecGroup(bpy.types.PropertyGroup):
    name: StringProperty(name="Name", description="Double-click: another name", update=_changed)
    kind: EnumProperty(items=KINDS)
    preset: BoolProperty(options={'HIDDEN'})
    store_default: BoolProperty(name="Store as Default", default=False, update=_store_changed, description="Alias: off. The group is in the editor of "
                                "every file, until it is deleted; without the objects, planes and curves of this file")
    default_id: StringProperty(options={'HIDDEN'})
    lock_curvature: BoolProperty(name="Lock Curvature", default=False, update=_changed, description="Alias: off. Prevents accidental modification of the "
                                 "curvature combs when using the global Comb scale or Samples sliders")
    on: BoolProperty(name="Visible", default=True, update=_changed, description="Show this group's sections")
    curvature: BoolProperty(name="Curvature", default=False, update=_changed, description="Alias: off. Curvature combs on this group's sections")
    use_x: BoolProperty(name="X", default=True, update=_changed, description="Alias: on. Sections across X")
    use_y: BoolProperty(name="Y", default=True, update=_changed, description="Alias: on. Sections across Y")
    use_z: BoolProperty(name="Z", default=True, update=_changed, description="Alias: on. Sections across Z")
    step_x: _axis_prop("sc_step_x", 0.1, "Step X", "Alias: 100 mm. From one section to the next", min=1e-9)
    step_y: _axis_prop("sc_step_y", 0.1, "Step Y", "Alias: 100 mm. From one section to the next", min=1e-9)
    step_z: _axis_prop("sc_step_z", 0.1, "Step Z", "Alias: 100 mm. From one section to the next", min=1e-9)
    auto_range: BoolProperty(name="Auto Range", default=True, update=_changed, description="Alias: on. Over the box of the objects, at multiples "
                             "of Step from the origin; off: from Start to End")
    start_x: _axis_prop("sc_start_x", -5.0, "Start X", "Alias: -5000 mm. The first section (Auto Range off); Start = End gives one")
    start_y: _axis_prop("sc_start_y", -5.0, "Start Y", "Alias: -5000 mm. The first section (Auto Range off); Start = End gives one")
    start_z: _axis_prop("sc_start_z", -5.0, "Start Z", "Alias: -5000 mm. The first section (Auto Range off); Start = End gives one")
    end_x: _axis_prop("sc_end_x", 5.0, "End X", "Alias: 5000 mm. No section beyond it (Auto Range off)")
    end_y: _axis_prop("sc_end_y", 5.0, "End Y", "Alias: 5000 mm. No section beyond it (Auto Range off)")
    end_z: _axis_prop("sc_end_z", 5.0, "End Z", "Alias: 5000 mm. No section beyond it (Auto Range off)")
    axis: EnumProperty(items=[(a, a, "") for a in "XYZ"], update=_changed)
    location: _axis_prop("sc_location", 0.0, "Section Location", "A new section here: +")
    values: CollectionProperty(type=SurfcoreXsecValue)
    value_index: IntProperty(default=-1)
    refs: CollectionProperty(type=SurfcoreXsecRef)
    number: IntProperty(name="Number of Planes", default=1, min=1, soft_max=50, max=MOST, update=_changed,
                        description="Alias: 1. The first in the plane, the others along its +Z")
    step: _axis_prop("sc_step", 0.1, "Step Size", "Alias: 100 mm. From one plane to the next", min=1e-9)
    mirror: BoolProperty(name="Mirror Planes", default=False, update=_changed, description="Alias: off. On both sides of the plane")
    tx: _axis_prop("sc_tx", 0.0, "Translate X", "A point of the plane")
    ty: _axis_prop("sc_ty", 0.0, "Translate Y", "A point of the plane")
    tz: _axis_prop("sc_tz", 0.0, "Translate Z", "A point of the plane")
    rotate: FloatVectorProperty(name="Rotate", size=3, subtype='EULER', unit='ROTATION', update=_changed,
                                description="0 0 0 is a horizontal plane; X first, then Y, then Z")
    chain: BoolProperty(name="Chain Select", default=False, update=_changed,
                        description="Alias: off. A driving or reference curve brings the curves going on into it tangentially")
    radial: IntProperty(name="Number of Planes", default=10, min=1, soft_max=100, max=MOST, update=_changed,
                        description="Alias: 10. Evenly spaced by length over the driving curves")
    curv_scale: FloatProperty(name="Curvature Scale", default=1.0, min=0.0, soft_max=100.0, update=_changed, description="Length of the combs")
    curv_samples: IntProperty(name="Curvature Samples", default=20, min=2, max=2000, update=_changed, description="Alias: 20. Quills per section")
    objects: CollectionProperty(type=SurfcoreXsecRef)


class SurfcoreXsections(bpy.types.PropertyGroup):
    groups: CollectionProperty(type=SurfcoreXsecGroup)
    index: IntProperty(default=0)
    shown: BoolProperty(default=False, options={'HIDDEN'})
    global_curv_scale: FloatProperty(default=1.0, options={'HIDDEN'})        # the combs' global Comb scale and Samples as last seen
    global_curv_samples: IntProperty(default=40, options={'HIDDEN'})
    all_objects: BoolProperty(name="All Objects", default=False,
                              description="Alias: off. New and Apply take every visible surface and mesh, Clear takes the sections from all; off: "
                                          "the picked ones")


CLASSES = (SurfcoreXsecRef, SurfcoreXsecValue, SurfcoreXsecGroup, SurfcoreXsections, SURFCORE_UL_xsec_groups, SURFCORE_UL_xsec_values,
           SURFCORE_MT_xsec_new, SURFCORE_MT_xsec_delete, SURFCORE_MT_xsec_tools, SURFCORE_OT_cross_section_editor, SURFCORE_OT_xsec_new,
           SURFCORE_OT_xsec_delete, SURFCORE_OT_xsec_apply, SURFCORE_OT_xsec_clear, SURFCORE_OT_xsec_value, SURFCORE_OT_xsec_refs)


def register():
    from .units import real_lengths
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.utils.register_class(real_lengths(SURFCORE_OT_xsec_promote))
    bpy.types.Scene.surfcore_xsec = PointerProperty(type=SurfcoreXsections)
    STATE["handle"] = bpy.types.SpaceView3D.draw_handler_add(_draw, (), 'WINDOW', 'POST_VIEW')


def unregister():
    if bpy.app.timers.is_registered(store_defaults):
        bpy.app.timers.unregister(store_defaults)
    if STATE["handle"] is not None:
        bpy.types.SpaceView3D.draw_handler_remove(STATE["handle"], 'WINDOW')
        STATE["handle"] = None
    invalidate()
    if hasattr(bpy.types.Scene, "surfcore_xsec"):
        del bpy.types.Scene.surfcore_xsec
    bpy.utils.unregister_class(SURFCORE_OT_xsec_promote)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
