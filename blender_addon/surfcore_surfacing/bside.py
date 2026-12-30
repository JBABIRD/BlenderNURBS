# SPDX-License-Identifier: GPL-3.0-or-later
"""Pick B-Side (Surfcore's own, user request 2026-12-30): a click on any surface of one side of a part with a wall thickness (sheet metal, a
moulding) picks that whole side, with ribs, bosses and clips on it, and the narrow faces of the material thickness, to be deleted in one go.

The measuring is in the core (surfcore/src/wallside.rs: what lies opposite what through the material, which faces run on into each other, where the
material ends). Here: which surfaces belong to the part (`part_of`), which of its faces make up the two sides (`sides`, plain Python), the tool."""
import heapq

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, StringProperty

from .units import real_length_property

END = 0.35              # a face is the end of a wall from this share of it, unless WALLED of it has another face opposite
NARROW_END = 0.18       # ... a face as narrow as the walls are thick from this one (a rim rounded in one face ends the wall in its middle only)
WALLED = 0.45
CUT = 0.5               # a common edge along which the material ends for this share does not join its two faces
OPEN = 0.02             # share of a piece's border without a neighbour from which it may belong with other open pieces (a rim that is missing)
UNSURE = 0.25           # both sides lie opposite themselves for more than this share: not told apart
SLENDER = 8.0           # a wall's sides are at least so many times wider than it is thick; below THICKSET times it says so
THICKSET = 12.0
SPREAD = 10.0           # ... and when the thickest wall is more than so many times the thinnest
MOSTLY = 0.7            # ... and when less of its area than this has a wall behind it


# --------------------------------------------------------------------------- the sides (no Blender)

class Walls:
    """What the core's part_walls measured; border: the lengths of the faces' borders."""

    def __init__(self, data, border):
        self.border = border
        (self.area, self.end, self.wall, self.vector, self.contacts, self.opposite, self.thickness, self.limit, self.range) = data
        self.n = len(self.area)

    def ends(self):
        """Which faces close the end of a wall."""
        return [s < WALLED and (e >= END or e >= NARROW_END and n) for e, s, n in zip(self.end, self.wall, self.narrow())]

    def narrow(self):
        """Which faces are strips no wider than a wall is thick."""
        return [2.0 * a < 0.9 * self.limit * b for a, b in zip(self.area, self.border)]


def _find(up, i):
    while up[i] != i:
        up[i] = up[up[i]]
        i = up[i]
    return i


def _joined(n, pairs):
    """The groups of the numbers 0 .. n - 1 that `pairs` join: each one's group number."""
    up = list(range(n))
    for a, b in pairs:
        a, b = _find(up, a), _find(up, b)
        if a != b:
            up[max(a, b)] = min(a, b)
    return [_find(up, i) for i in range(n)]


class Result:
    """picked: the faces of the clicked side; other: of the side opposite; rim: the faces between them; unclear: in neither; joined: places where the
    two sides run into each other without a rim; thickness: the usual one between them (mm); problem: why there is nothing to pick."""

    def __init__(self, problem=""):
        self.picked, self.other, self.rim, self.unclear, self.joined, self.unsure, self.problem = [], [], [], [], [], False, problem
        self.thickness = 0.0


def sides(w, start):
    """The two sides of the part, seen from face `start`."""
    total = sum(w.area)
    walled = sum(a * s for a, s in zip(w.area, w.wall))
    if w.thickness <= 0.0 or walled < 0.3 * total or (0.5 * total) ** 0.5 < SLENDER * w.thickness:
        return Result("no wall thickness found, the part is solid or open")
    r = _sides(w, start)
    r.unsure |= not r.problem and (walled < MOSTLY * total or (0.5 * total) ** 0.5 < THICKSET * w.thickness or w.range[1] > SPREAD * w.range[0])
    return r


def _sides(w, start):
    ends = w.ends()
    kept = [(a, b) for a, b, _l, e in w.contacts if e < CUT and not ends[a] and not ends[b]]
    piece = _joined(w.n, kept)
    side = _two_sides(w, ends, piece)
    r = _result(w, ends, side, start)
    if not ends[start] and (not r.other or min(_self_share(w, r.picked), _self_share(w, r.other)) > UNSURE):
        # the sides run into each other somewhere (no rim there, or one that was not seen): both grown at once from the clicked face
        none = all(k is None for k in side)
        side = _grown(w, ends, kept, start)
        g = _result(w, ends, side, start)
        if g.other and min(_self_share(w, g.picked), _self_share(w, g.other)) <= UNSURE:
            g.joined = [(a, b) for a, b in kept if None not in (side[a], side[b]) and side[a] != side[b]]
            return g
        if not r.other:
            return r if r.problem and not none else Result("the two sides could not be told apart")
        r.unsure = True
    return r


def between(w, r):
    """The usual thickness between the two sides (not that of the ribs), by area."""
    a, b = set(r.picked), set(r.other)
    ts = sorted((t, x) for f, g, x, t in w.opposite if f in a and g in b or f in b and g in a)
    half = 0.5 * sum(x for _t, x in ts)
    for t, x in ts:
        half -= x
        if half <= 0.0:
            return t
    return w.thickness


def _self_share(w, faces):
    """The share of the faces' wall area that lies opposite these faces themselves (ribs do; a visible side does not)."""
    inside = set(faces)
    own = sum(a for f, g, a, _t in w.opposite if f in inside and g in inside)
    rest = sum(a for f, g, a, _t in w.opposite if f in inside and g not in inside)
    return own / (own + rest) if own + rest > 0.0 else 0.0


def _two_sides(w, ends, piece):
    """Per face 0, 1 or None: the pieces (faces joined without passing the end of a wall) shared out between two sides. The two that lie opposite
    each other most are the first ones; each further one goes where it fits better: not to what lies opposite it, to what it meets over the end
    of a wall (the inside of a boss, the pockets between ribs), and to what faces the same way."""
    area, vector, facing, over = {}, {}, {}, {}
    for f in range(w.n):
        if not ends[f]:
            p = piece[f]
            area[p] = area.get(p, 0.0) + w.area[f]
            vector[p] = vector.get(p, 0.0) + np.array(w.vector[f])
    for f, g, a, _t in w.opposite:
        if not ends[f] and not ends[g] and piece[f] != piece[g]:
            for p, q in ((piece[f], piece[g]), (piece[g], piece[f])):
                facing.setdefault(p, {})[q] = facing.get(p, {}).get(q, 0.0) + a
    beside = {}
    for a, b, l, _e in w.contacts:
        for x, y in ((a, b), (b, a)):
            if ends[x] and not ends[y]:
                beside.setdefault(x, {})[piece[y]] = beside.get(x, {}).get(piece[y], 0.0) + l
        if not ends[a] and not ends[b] and piece[a] != piece[b]:
            beside.setdefault((a, b), {}).update({piece[a]: l, piece[b]: l})
    for m in beside.values():
        for p in m:
            for q in m:
                if p != q:
                    over.setdefault(p, {})[q] = over.get(p, {}).get(q, 0.0) + min(m[p], m[q])
    of = {}
    best = max(((a, p, q) for p, m in facing.items() for q, a in m.items() if p < q), default=None)
    if best is not None:
        of[best[1]], of[best[2]] = 0, 1
        for start in best[1:]:                              # what hangs on it is weighed against its whole side
            vector[("side", of[start])] = vector[start].copy()
        left = set(area) - set(of)

        def known(p):
            return sum(a for q, a in facing.get(p, {}).items() if q in of) + 1e-9 * area[p] * any(q in of for q in over.get(p, {}))
        while left:
            p = max(left, key=lambda p: (known(p), area[p], -p))
            if known(p) <= 0.0:
                break
            left.discard(p)
            score = [0.0, 0.0]
            for table, sign in ((facing, -1.0), (over, 1.0)):
                m = {q: a for q, a in table.get(p, {}).items() if q in of}
                s = sum(m.values())
                for q, a in m.items():
                    score[of[q]] += sign * a / s
            v = float(np.linalg.norm(vector[p]))
            for k in (0, 1):
                n = vector[("side", k)]
                l = v * float(np.linalg.norm(n))
                if l > 0.0:
                    score[k] += float(vector[p] @ n) / l * min(1.0, v / (0.1 * area[p]))
            of[p] = int(score[1] > score[0])
            vector[("side", of[p])] = vector[("side", of[p])] + vector[p]
    return [None if ends[f] else of.get(piece[f]) for f in range(w.n)]


def _grown(w, ends, kept, start):
    """Per face 0, 1 or None: both sides grown from the clicked face and what lies opposite it, over common edges and through the material; a narrow strip
    with nothing opposite is dear to pass (it may be a rim, or the rounding at a rib's foot)."""
    near, across = {}, {}
    for a, b in kept:
        near.setdefault(a, []).append(b)
        near.setdefault(b, []).append(a)
    for f, g, a, _t in w.opposite:
        if a > 0.5 * w.area[f] and f != g:
            across.setdefault(f, []).append(g)
    dear = [2.5 if n and s < WALLED else 1.0 for n, s in zip(w.narrow(), w.wall)]
    side, todo = [None] * w.n, [(0.0, start, 0)]
    while todo:
        c, f, k = heapq.heappop(todo)
        if side[f] is not None or ends[f]:
            continue
        side[f] = k
        for g in near.get(f, ()):
            if side[g] is None:
                heapq.heappush(todo, (c + dear[g], g, k))
        for g in across.get(f, ()):
            if side[g] is None:
                heapq.heappush(todo, (c + 1.25, g, 1 - k))
    between = [f for f in near if dear[f] > 1.0 and len({side[g] for g in near[f]} - {None}) > 1]
    for f in between:                       # (a rim that was not seen as the end of a wall)
        side[f] = None
    return side


def _result(w, ends, side, start):
    """The picks from every face's side: the ends of walls that touch one side only (the top of a rib) belong to it, the others are the rim; strips with
    nothing opposite likewise."""
    side = list(side)
    near = {}
    ends = [e or k is None and n for e, k, n in zip(ends, side, w.narrow())]
    for a, b, _l, _e in w.contacts:
        for x, y in ((a, b), (b, a)):
            if ends[x]:
                near.setdefault(x, set()).add(y)
    rim = {f for f in near if len({side[g] for g in near[f] if side[g] is not None}) > 1}
    todo = [f for f in near if f not in rim]
    while todo:
        # (a rib's end between its top and its foot, a rounding beside the rim: known once its neighbours are)
        now = {f: {side[g] for g in near[f] if side[g] is not None} for f in todo}
        rim |= {f for f, s in now.items() if len(s) > 1}
        now = {f: s.pop() if len(s) == 1 else None for f, s in now.items() if s}
        if not now:
            break
        for f, k in now.items():
            side[f] = k
        todo = [f for f in todo if f not in now]
    r = Result()
    k = side[start]
    r.rim = sorted(rim | {f for f in todo if near[f] & rim})
    if k is None:
        r.problem = "this surface is part of the rim, click one of the side to go" if ends[start] else "nothing lies opposite this surface"
        return r
    r.picked = [f for f in range(w.n) if side[f] == k]
    r.other = [f for f in range(w.n) if side[f] == 1 - k]
    out = set(r.rim)
    r.unclear = [f for f in range(w.n) if side[f] is None and f not in out]
    return r


# --------------------------------------------------------------------------- the part

_kept = {}              # the last part's data: {"faces": (key, ...), "near": (key, ...), "walls": (key, ...)}


def _once(what, key, make):
    if _kept.get(what, (None,))[0] != key:
        _kept[what] = (key, make())
    return _kept[what][1]


def members(context, ob):
    """The surfaces that may belong to the part `ob` is of, `ob` with them: the visible ones of its group (as Pick Object takes it: never the whole
    imported file), else all that are in no group of the same file."""
    from .grouping import file_of, inner_group
    from .importing import _faces
    group, home = inner_group(ob), file_of(ob)
    return [o for o in _faces(context) if inner_group(o) == group and (group is not None or file_of(o) == home) or o == ob]


def mesh_of(ob, mm):
    """A surface's display for the core: points, triangles, and its place in mm; None without one."""
    from . import display_child
    d = display_child(ob)
    if d is None or d.type != 'MESH' or not d.data.polygons:
        return None
    me = d.data
    co = np.empty(3 * len(me.vertices), np.float32)
    me.vertices.foreach_get("co", co)
    if len(me.loops) == 3 * len(me.polygons):           # triangles only
        tri = np.empty(len(me.loops), np.int32)
        me.loops.foreach_get("vertex_index", tri)
    else:
        me.calc_loop_triangles()
        tri = np.empty(3 * len(me.loop_triangles), np.int32)
        me.loop_triangles.foreach_get("vertices", tri)
    m = np.array(d.matrix_world, dtype=np.float64)[:3] * mm
    return co.tobytes(), tri.tobytes(), m.ravel().tolist()


def part_of(near, border, start):
    """(The faces of the body that face `start` is of: all that hang together over common edges; the other open bodies' faces, as lists: when that body is
    open (its border has no neighbour: no rim), the other side is one of them.)"""
    piece = _bodies(near, border)
    length, lone = {}, {}
    for p, (l, o) in zip(piece, border):
        length[p] = length.get(p, 0.0) + l
        lone[p] = lone.get(p, 0.0) + o
    mine = piece[start]
    of = {}
    for f, p in enumerate(piece):
        if p == mine or lone[mine] > OPEN * length[mine] and lone[p] > OPEN * length[p]:
            of.setdefault(p, []).append(f)
    return of.pop(mine), list(of.values())


def facing(w, own, others):
    """Those of the lists of faces `others` that lie opposite the faces `own` through a wall, over a good share of the smaller one, and those opposite these."""
    of = {f: i for i, fs in enumerate(others) for f in fs}
    of.update(dict.fromkeys(own, -1))
    area, met = {}, {}
    for f, i in of.items():
        area[i] = area.get(i, 0.0) + w.area[f]
    for f, g, a, _t in w.opposite:
        for p, q in ((of[f], of[g]), (of[g], of[f])):
            met[(p, q)] = met.get((p, q), 0.0) + 0.5 * a
    got = {-1}
    for _ in range(2):
        got |= {q for (p, q), a in met.items() if p in got and a > 0.2 * min(area[p], area[q])}
    return [others[i] for i in sorted(got - {-1})]


def _bodies(near, border):
    """Per face the number of the body it is of. Where bodies touch along an edge more than two faces meet: such an edge joins nothing at first. What has no
    other neighbour there then goes to the body with which it has most of those edges in common, as long as that is open there."""
    n = len(border)
    body = _joined(n, [(a, b) for a, b, _l, m in near if m < 0.5])
    left = [(a, b, l) for a, b, l, m in near if m >= 0.5]
    free = [l for l, _o in border]
    for a, b, l, m in near:
        if m < 0.5:
            free[a] -= l
            free[b] -= l
    while left:
        # (two that already are one body have their common edges settled between them)
        between = {}
        for a, b, l in left:
            if min(free[a], free[b]) > 0.5 * l:
                p, q = body[a], body[b]
                between.setdefault((min(p, q), max(p, q)), []).append((a, b, l))
        if not between:
            break
        best = max(between, key=lambda pq: (pq[0] == pq[1], round(sum(l for _a, _b, l in between[pq]), 1),       # (then: nearest in the file's order)
                                            -sum(abs(a - b) for a, b, _l in between[pq]), -pq[0], -pq[1]))
        done = set()
        for a, b, l in between[best]:
            if min(free[a], free[b]) > 0.5 * l:
                free[a] -= l
                free[b] -= l
            done.add((a, b))
        left = [c for c in left if c[:2] not in done]
        body = [best[0] if x == best[1] else x for x in body]
    return body


def find(context, ob, thickness=0.0, gap=None):
    """The sides of the part `ob` is of: (Result with names instead of numbers, Walls or None). thickness, gap: in the scene's units."""
    from . import mm_per_unit, sc
    from .importing import _fingerprint
    mm = mm_per_unit(context.scene)
    gap = 0.1 if gap is None else max(gap * mm, 1e-4)
    if not hasattr(sc, "part_walls"):
        return Result("the native core is older than this tool"), None
    obs = members(context, ob)
    key = (mm, tuple(_fingerprint(o) for o in obs))

    def meshes():
        got = [(o.name, mesh_of(o, mm)) for o in obs]
        return [n for n, m in got if m], [m for _n, m in got if m]
    names, faces = _once("faces", key, meshes)
    if ob.name not in names:
        return Result("this surface has no shaded display"), None
    near, border = _once("near", (key, gap), lambda: sc.part_neighbours(faces, gap))
    start = names.index(ob.name)
    part, others = part_of(near, border, start)

    def walls(part, ends):
        first = part.index(start)
        return Walls(sc.part_walls([faces[i] for i in part], gap, thickness * mm, first, ends), [border[i][0] for i in part])
    if others:
        def with_others():
            every = sorted(part + sum(others, []))
            at = {f: i for i, f in enumerate(every)}
            return sum(facing(walls(every, False), [at[f] for f in part], [[at[f] for f in fs] for fs in others]), []), every
        more, every = _once("open", (key, gap, thickness * mm, start), with_others)
        part = sorted(part + [every[i] for i in more])
    w = _once("walls", (key, gap, thickness * mm, start, tuple(part)), lambda: walls(part, True))
    r = sides(w, part.index(start))
    r.thickness = between(w, r)
    for what in ("picked", "other", "rim", "unclear"):
        setattr(r, what, [names[part[i]] for i in getattr(r, what)])
    r.joined = [(names[part[a]], names[part[b]]) for a, b in r.joined]
    return r, w


def _many(n, what):
    return f"{n} {what}{'' if n == 1 else 's'}"


def describe(r, w, picked, rim, other_side):
    """What the status text says, and whether it is a warning."""
    low, high = (round(x, 2) for x in w.range)
    text = [f"{_many(picked, 'surface')}{' of the other side' if other_side else ''}",
            f"wall {r.thickness:.3g} mm" + (f" ({low:g} to {high:g})" if high - low > 0.05 * r.thickness else ""),
            f"{_many(len(r.rim), 'rim face')} {'picked too' if rim else 'left out'}" if r.rim else "no rim faces"]
    warn = []
    if r.joined:
        warn.append(f"the sides run into each other at {_many(len(r.joined), 'edge')} without a rim (near {r.joined[0][0]}): check the picks there")
    if r.unsure:
        warn.append("the sides could not be told apart everywhere: check the picks")
    if r.unclear:
        warn.append(f"{_many(len(r.unclear), 'surface')} with nothing opposite left out")
    return ", ".join(text) + ("; " + "; ".join(warn) if warn else ""), bool(warn)


# --------------------------------------------------------------------------- the tool

NAMES = ("rim", "other_side", "thickness", "gap")
RIM_TIP = "Pick the narrow faces of the material thickness too, along the part's border and in its holes; off: they stay unpicked"
OTHER_TIP = "Pick the side opposite the clicked one (click the side to keep)"
THICK_TIP = "The largest wall thickness: what lies farther apart is no wall. 0: measured on the part"
GAP_TIP = "The largest gap between two surfaces that still count as neighbours"


class SurfcoreBSideSettings(bpy.types.PropertyGroup):
    rim: BoolProperty(name="Rim", default=True, description=RIM_TIP)
    other_side: BoolProperty(name="Other Side", default=False, description=OTHER_TIP)
    thickness: real_length_property("thickness_m", 0.0, name="Largest Thickness", min=0.0, precision=3, description=THICK_TIP)
    gap: real_length_property("gap_m", 1e-4, name="Maximum Gap", min=0.0, precision=4, description=GAP_TIP)


def draw_settings(layout, scene):
    col = layout.column(align=True)
    for n in NAMES:
        col.prop(scene.surfcore_bside, n)


class _BSideOptions:
    """The options are the scene's: shown in the option box, the sidebar and the options window of a click."""

    def take(self, scene):
        for n in NAMES:
            if not self.properties.is_property_set(n):
                setattr(self, n, getattr(scene.surfcore_bside, n))

    def give(self, scene):
        for n in NAMES:
            if self.properties.is_property_set(n):
                setattr(scene.surfcore_bside, n, getattr(self, n))

    def draw(self, context):
        self.layout.use_property_split = True
        for n in NAMES:
            self.layout.prop(self, n)


def _options():
    keep = {'SKIP_SAVE'}
    return {"rim": BoolProperty(name="Rim", default=True, description=RIM_TIP, options=keep),
            "other_side": BoolProperty(name="Other Side", default=False, description=OTHER_TIP, options=keep),
            "thickness": FloatProperty(name="Largest Thickness", default=0.0, min=0.0, precision=3, subtype='DISTANCE', description=THICK_TIP, options=keep),
            "gap": FloatProperty(name="Maximum Gap", default=0.0, min=0.0, precision=4, subtype='DISTANCE', description=GAP_TIP, options=keep)}


class SURFCORE_OT_pick_bside(_BSideOptions, bpy.types.Operator):
    """Pick B-Side: a click on a surface picks the whole side of the part it is on, with its ribs and bosses and the rim, to be deleted in one go"""
    bl_idname = "surfcore.pick_bside"
    bl_label = "Pick B-Side"
    bl_options = {'REGISTER', 'UNDO'}
    __annotations__ = _options()

    def invoke(self, context, event):
        self.take(context.scene)
        return self.execute(context)

    def execute(self, context):
        self.give(context.scene)
        bpy.ops.surfcore.pick_mode(mode="BSIDE")
        return {'FINISHED'}


class SURFCORE_OT_pick_bside_from(_BSideOptions, bpy.types.Operator):
    """Pick the side of a part that a surface is on"""
    bl_idname = "surfcore.pick_bside_from"
    bl_label = "Pick B-Side"
    bl_options = {'REGISTER', 'UNDO'}
    __annotations__ = dict(_options(), surface=StringProperty(options={'HIDDEN', 'SKIP_SAVE'}),
                           how=EnumProperty(items=[(k, k.title(), "") for k in ("REPLACE", "TOGGLE", "ADD", "REMOVE")], default="REPLACE",
                                            options={'HIDDEN', 'SKIP_SAVE'}))

    def execute(self, context):
        from . import is_surface
        from .picking import apply_pick
        self.take(context.scene)
        self.give(context.scene)
        ob = context.scene.objects.get(self.surface)
        if not is_surface(ob):
            self.report({'WARNING'}, "Pick B-Side: click a surface")
            return {'CANCELLED'}
        context.window.cursor_set('WAIT')
        try:
            r, w = find(context, ob, self.thickness, self.gap)
        finally:
            context.window.cursor_set('DEFAULT')
        take = r.other if self.other_side else r.picked
        if r.problem or not take:
            self.report({'WARNING'}, f"Pick B-Side: {r.problem or 'there is no other side'}, nothing picked")
            return {'CANCELLED'}
        obs = [context.scene.objects[n] for n in take + (r.rim if self.rim else [])]
        how = self.how
        if how == "TOGGLE":
            how = "REMOVE" if ob.select_get() else "ADD"
        apply_pick(context, obs, how)
        text, warn = describe(r, w, len(take), self.rim, self.other_side)
        self.report({'WARNING' if warn else 'INFO'}, "Pick B-Side: " + text)
        return {'FINISHED'}


def clicked(context, ob, how):
    """A click in the pick mode: the pick is an operation of its own, so that it is one undo step and has its options in the window."""
    from .prompts import _later, internal
    win, area, region, name = context.window, context.area, context.region, ob.name

    def start():
        with context.temp_override(window=win, area=area, region=region), internal():
            bpy.ops.surfcore.pick_bside_from('EXEC_DEFAULT', True, surface=name, how=how)
    _later(start)


CLASSES = (SurfcoreBSideSettings, SURFCORE_OT_pick_bside, SURFCORE_OT_pick_bside_from)


def register():
    from .prompts import _options_box
    _options_box(SURFCORE_OT_pick_bside)
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.surfcore_bside = bpy.props.PointerProperty(type=SurfcoreBSideSettings)


def unregister():
    if hasattr(bpy.types.Scene, "surfcore_bside"):
        del bpy.types.Scene.surfcore_bside
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
