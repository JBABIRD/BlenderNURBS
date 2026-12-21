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
Not built: Store as Default, Lock Curvature (there are no global sliders it would guard against), surface edges and isoparms as driving
curves (Duplicate Curve makes curves of them).
"""
import bpy
import numpy as np
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty, PointerProperty, \
    StringProperty
from mathutils import Euler, Matrix, Vector

from . import dynsection

STATE = {"handle": None, "cuts": {}, "boxes": {}, "drawn": {}, "chains": {}}        # kept results: per object (session uid)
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


def _changed(_self, _context):
    _redraw()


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
        from .curveedit import world
        curves = [world(o) for o in chained(group, _alive(group.refs))]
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
        for k in ("cuts", "boxes", "drawn"):
            STATE[k].clear()
        return
    if STATE["cuts"] or STATE["boxes"] or STATE["drawn"]:
        for n in names:
            o = bpy.data.objects.get(n)
            if o is not None:
                STATE["cuts"].pop(o.session_uid, None)
                STATE["boxes"].pop(o.session_uid, None)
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
    """Alias' three groups across X, Y and Z every 100 mm."""
    if any(g.preset for g in xs.groups):
        return
    for i, a in enumerate("xyz"):
        g = xs.groups.add()
        g.name, g.kind, g.preset = a.upper(), "INCREMENT", True
        for b in "xyz":
            setattr(g, "use_" + b, a == b)
        xs.groups.move(len(xs.groups) - 1, i)
    STATE["drawn"].clear()


def add_refs(refs, obs):
    have = {r.ob for r in refs}
    for o in obs:
        if o not in have:
            refs.add().ob = o


def targets(context, xs):
    """The objects Apply and New work on: the picked surfaces and meshes, with All Objects every visible one."""
    if xs.all_objects:
        return [o for o in context.visible_objects if dynsection.can_cut(o)]
    return dynsection.picked(context)


def references(context, kind):
    """The picked objects a group of this kind takes as its planes or driving curves."""
    from .curves import is_sc_curve
    from .surftools import _pick_order
    order = {n: i for i, n in enumerate(_pick_order)}
    obs = sorted(context.selected_objects, key=lambda o: order.get(o.name, -1))
    pl = [o for o in obs if o.get("sc_construction") == "PLANE"]
    curves = [o for o in obs if is_sc_curve(o)]
    return {"REFERENCE": pl + [o for o in curves if curve_plane(o) is not None], "PLANAR": pl[:1], "RADIAL": curves}.get(kind, [])


def new_group(context, kind, axis="X"):
    """A group of sections, applied to the picked objects (All Objects: to every visible one)."""
    xs = settings(context)
    ensure_presets(xs)
    obs = targets(context, xs)
    g = xs.groups.add()
    names = {x.name for x in xs.groups}
    base, n = "My XSections", 1                              # Alias' stored name
    while (name := base if n == 1 else f"{base}#{n}") in names:
        n += 1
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
                "RADIAL": "pick the driving curves, then Set References"}.get(self.kind)
        if need and not len(g.refs):
            self.report({'INFO'}, f"{g.name}: {need}")
        elif not len(g.objects):
            self.report({'INFO'}, f"{g.name}: pick surfaces or meshes, then Apply")
        _redraw()
        return {'FINISHED'}


class SURFCORE_OT_xsec_delete(bpy.types.Operator):
    """Deletes the active group of sections, or all groups; those across X, Y and Z stay"""
    bl_idname = "surfcore.xsec_delete"
    bl_label = "Delete Cross Sections"
    bl_options = {'UNDO', 'INTERNAL'}
    every: BoolProperty(name="All", options={'SKIP_SAVE'})

    def execute(self, context):
        xs = settings(context)
        gone = [i for i, g in enumerate(xs.groups) if not g.preset and (self.every or i == xs.index)]
        if not gone:
            self.report({'INFO'}, "Cross Section Editor: the groups across X, Y and Z cannot be deleted")
            return {'CANCELLED'}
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
    """Takes the picked construction planes, plane section curves or driving curves for the active group"""
    bl_idname = "surfcore.xsec_refs"
    bl_label = "Set References"
    bl_options = {'UNDO', 'INTERNAL'}

    def execute(self, context):
        xs = settings(context)
        g = xs.groups[xs.index] if 0 <= xs.index < len(xs.groups) else None
        obs = references(context, g.kind) if g is not None else []
        if not obs and (g is None or g.kind != "PLANAR"):
            self.report({'INFO'}, "Cross Section Editor: pick the " + ("driving curves" if g is not None and g.kind == "RADIAL" else
                                                                      "construction planes or plane section curves") + " first")
            return {'CANCELLED'}
        g.refs.clear()
        add_refs(g.refs, obs)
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


def promote(context, group, tol, sort=True, merge=True):
    """The group's sections as curves of degree 1 within tol of them. Returns the curve objects."""
    from . import is_surface
    from .curveedit import new_curve, sort_sections
    from .diagnose import face_of
    from .groups import alias_name
    pl, faces, by_plane = planes(group), {}, {}
    for name, k, pts in sections(group):
        P = np.array(pts, dtype=float)
        ob = bpy.data.objects[name]
        if is_surface(ob):
            if name not in faces:
                faces[name] = face_of(ob)[0]
            try:
                P = chords(dynsection.section_curve(faces[name], np.array(pl[k][0]), np.array(pl[k][1].col[2]), pts, 0.2 * tol), 0.4 * tol)
            except (ValueError, RuntimeError):
                continue
        by_plane.setdefault(k, []).append(P)
    made = []
    for k in sorted(by_plane):
        lines = merged(by_plane[k], context.scene.surfcore_tol_position) if merge else by_plane[k]
        for P in lines:
            P = thin(P, 0.4 * tol)
            if len(P) >= 2 and np.linalg.norm(np.diff(P, axis=0), axis=1).sum() > 0.0:
                made.append(new_curve(context, alias_name("xsec"), dynsection.polyline_curve(P)))
    if sort and made:
        sort_sections(context, made)
    return made


class SURFCORE_OT_xsec_promote(bpy.types.Operator):
    """Promote (Cross Section Editor, Tools): the sections of the active group as section curves of degree 1; Fit Curve makes smooth
    curves of them"""
    bl_idname = "surfcore.xsec_promote"
    bl_label = "Promote"
    bl_options = {'REGISTER', 'UNDO'}
    sort: BoolProperty(name="Sort Sections", default=True,
                       description="Alias: on. Into the layers X_sections, Y_sections, Z_sections and Other_sections")
    merge: BoolProperty(name="Merge Sections", default=True,
                        description="Alias: on. Pieces that meet in the same plane (Position tolerance) become one curve")
    tolerance: FloatProperty(name="Tolerance", default=0.0001, min=1e-8, unit='LENGTH', precision=4,
                             description="Alias: 0.1 mm. How far the curves may lie from the sections")

    def execute(self, context):
        xs = settings(context)
        g = xs.groups[xs.index] if 0 <= xs.index < len(xs.groups) else None
        made = promote(context, g, self.tolerance, self.sort, self.merge) if g is not None else []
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
            col.prop(g, "chain")
            col.label(text=f"{'Driving curves' if g.kind == 'RADIAL' else 'Number of References'}: {n}")
        col.operator("surfcore.xsec_refs", text="Use Picked Plane" if g.kind == "PLANAR" else "Set References")
    if g.curvature:
        col = b.column(align=True)
        col.prop(g, "curv_scale")
        col.prop(g, "curv_samples")


# --------------------------------------------------------------------------- data

class SurfcoreXsecRef(bpy.types.PropertyGroup):
    ob: PointerProperty(type=bpy.types.Object)


class SurfcoreXsecValue(bpy.types.PropertyGroup):
    from .units import real_length_property as _rl
    at: _rl("sc_at", 0.0, name="Section Location", update=_changed, description="Where the section lies on the axis")
    del _rl


def _axis_prop(key, metres, name, text, **kw):
    from .units import real_length_property
    return real_length_property(key, metres, name=name, description=text, update=_changed, **kw)


class SurfcoreXsecGroup(bpy.types.PropertyGroup):
    name: StringProperty(name="Name", description="Double-click: another name")
    kind: EnumProperty(items=KINDS)
    preset: BoolProperty(options={'HIDDEN'})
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
    if STATE["handle"] is not None:
        bpy.types.SpaceView3D.draw_handler_remove(STATE["handle"], 'WINDOW')
        STATE["handle"] = None
    invalidate()
    if hasattr(bpy.types.Scene, "surfcore_xsec"):
        del bpy.types.Scene.surfcore_xsec
    bpy.utils.unregister_class(SURFCORE_OT_xsec_promote)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
