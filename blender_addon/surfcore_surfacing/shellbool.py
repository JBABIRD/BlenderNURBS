# SPDX-License-Identifier: GPL-3.0-or-later
"""Shell Subtract / Intersect / Union (Alias Surface Edit palette, Shells): booleans of two closed shells.

Every surface of one shell is intersected with every surface of the other; on each surface the
intersection chains (joined end to end) split its trimmed region; each region is kept or dropped
by whether a point of it lies inside the other shell (ray parity against the other shell's
display meshes):
    Union      A outside B, B outside A
    Intersect  A inside B,  B inside A
    Subtract   A outside B, B inside A (these turned around, so the result's normals point out)
Kept regions become the surfaces' trim loops; a surface keeping several regions is copied, one
copy per region. The result is one new shell (collection).
"""

import json

from .nametable import objects_by_name
from .tips import tip
import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty
from mathutils import Vector
from mathutils.bvhtree import BVHTree

OPS = [("UNION", "Union", "Combine the volumes"), ("INTERSECT", "Intersect", "Keep the common volume"),
       ("SUBTRACT", "Subtract", "The first shell minus the second")]


@objects_by_name()
def _shell_bvh(obs):
    """BVH tree of the shell's display meshes in world space."""
    from . import display_child
    verts, polys = [], []
    dg = bpy.context.evaluated_depsgraph_get()
    for o in obs:
        d = display_child(o) or o
        ev = d.evaluated_get(dg)
        me = ev.to_mesh()
        M = d.matrix_world
        base = len(verts)
        verts += [M @ v.co for v in me.vertices]
        polys += [[base + i for i in p.vertices] for p in me.polygons]
        ev.to_mesh_clear()
    return BVHTree.FromPolygons(verts, polys, epsilon=0.0)


def _inside(bvh, p, size):
    """Is world point p inside the closed mesh? Ray parity along three directions, majority."""
    votes = 0
    for d in (Vector((0.5773, 0.5774, 0.5775)), Vector((-0.31, 0.81, -0.5)), Vector((0.7, -0.2, 0.68))):
        d.normalize()
        o = Vector(p)
        n = 0
        for _ in range(200):
            hit, _nrm, _i, _dist = bvh.ray_cast(o, d)
            if hit is None:
                break
            n += 1
            o = hit + d * (1e-6 * size)
        votes += n % 2
    return votes >= 2


def _join(chains, tol):
    """Join uv polylines whose 3D ends meet: chains are lists of (point3, uv)."""
    chains = [list(c) for c in chains if len(c) >= 2]
    out = []
    while chains:
        cur = chains.pop()
        grown = True
        while grown:
            grown = False
            for i, c in enumerate(chains):
                ends = ((cur[-1][0], c[0][0], False, False), (cur[-1][0], c[-1][0], False, True),
                        (cur[0][0], c[-1][0], True, False), (cur[0][0], c[0][0], True, True))
                for a, b, front, rev in ends:
                    if np.linalg.norm(np.array(a) - np.array(b)) <= tol:
                        c2 = c[::-1] if rev else c
                        cur = (c2 + cur[1:]) if front else (cur + c2[1:])
                        chains.pop(i)
                        grown = True
                        break
                if grown:
                    break
        out.append(cur)
    return out


def _seg_dist(Q, poly):
    """Distance of points Q (n x 2) to the closed polygon's edges."""
    P = np.asarray(poly, dtype=np.float64)
    A, B = P, np.roll(P, -1, axis=0)
    AB = B - A
    L2 = np.maximum((AB * AB).sum(axis=1), 1e-300)
    t = np.clip(((Q[:, None, :] - A[None]) * AB[None]).sum(axis=2) / L2[None], 0.0, 1.0)
    C = A[None] + t[..., None] * AB[None]
    return np.sqrt(((Q[:, None, :] - C) ** 2).sum(axis=2)).min(axis=1)


def _point_in_region(outer, holes):
    """A uv point well inside the polygon `outer` and outside the holes: of random points inside,
    the one farthest from the region's boundary (a vertex average can sit on a cut line)."""
    from .surfedit import _inside as inpoly
    P = np.array(outer, dtype=np.float64)
    lo, hi = P.min(axis=0), P.max(axis=0)
    rng = np.random.default_rng(7)
    cand = lo + (hi - lo) * rng.random((600, 2))
    ok = [q for q in cand if inpoly(tuple(q), outer) and not any(inpoly(tuple(q), h) for h in holes)]
    if not ok:
        return None
    Q = np.array(ok)
    d = _seg_dist(Q, outer)
    for h in holes:
        d = np.minimum(d, _seg_dist(Q, h))
    return tuple(map(float, Q[int(np.argmax(d))]))

def _dedup(line, eps):
    """The polyline without consecutive repeated points (a zero-length end segment cannot be
    extended across the boundary)."""
    out = [line[0]]
    for p in line[1:]:
        if np.linalg.norm(np.array(p) - np.array(out[-1])) > eps:
            out.append(p)
    return out


def _split_jumps(line, jump):
    """Split a uv polyline where it jumps (across a seam of a closed surface, where the same 3D
    point has u at both ends of the domain)."""
    out, cur = [], [line[0]]
    for p in line[1:]:
        if np.linalg.norm(np.array(p) - np.array(cur[-1])) > jump:
            out.append(cur)
            cur = [p]
        else:
            cur.append(p)
    out.append(cur)
    return out


def _on_boundary(line, dom, eps):
    """Does the uv polyline lie entirely on one edge of the domain?"""
    (u0, u1), (v0, v1) = dom
    P = np.asarray(line, dtype=np.float64)
    return any(np.all(np.abs(P[:, k] - x) < eps) for k, x in ((0, u0), (0, u1), (1, v0), (1, v1)))


def _area(poly):
    P = np.asarray(poly, dtype=np.float64)
    return 0.5 * abs(float(np.dot(P[:, 0], np.roll(P[:, 1], -1)) - np.dot(P[:, 1], np.roll(P[:, 0], -1))))


def _split(split_polygon, outer, line, size_uv):
    """split_polygon, robust against a line through corners of the polygon: when a piece comes
    out degenerate, the line is nudged sideways by a tiny amount and the split tried again."""
    L = np.asarray(line, dtype=np.float64)
    d = L[-1] - L[0]
    n = np.array([-d[1], d[0]]) / (np.linalg.norm(d) or 1.0)
    for eps in (0.0, 1e-7, -1e-7, 1e-5, -1e-5):
        parts = split_polygon(outer, [tuple(p) for p in L + n * eps * size_uv])
        if parts is not None and min(_area(p) for p in parts) > 1e-10 * size_uv * size_uv:
            return parts
    return None


def _regions(ob, lines, size_uv):
    """Split the surface's trimmed region by the uv lines: [(outer, holes)]."""
    from .surfedit import _extend_line, _inside as inpoly, current_loops, split_polygon
    loops = current_loops(ob)
    regions = [(loops[0], loops[1:])]
    for line in lines:
        closed = np.linalg.norm(np.array(line[0]) - np.array(line[-1])) < 1e-4 * size_uv
        new = []
        for outer, holes in regions:
            if closed:
                poly = line[:-1]
                if inpoly(poly[0], outer) and not any(inpoly(poly[0], h) for h in holes):
                    inner_holes = [h for h in holes if inpoly(h[0], poly)]
                    new.append((outer, [h for h in holes if h not in inner_holes] + [poly]))
                    new.append((poly, inner_holes))
                    continue
                new.append((outer, holes))
                continue
            parts = _split(split_polygon, outer, _extend_line(line, 0.05 * size_uv), size_uv)
            if parts is None:
                new.append((outer, holes))
                continue
            for part in parts:
                new.append((part, [h for h in holes if inpoly(h[0], part)]))
        regions = new
    return regions


def _reversed_u(S, loops):
    """The surface turned around (u reversed) and its uv loops mirrored to match."""
    du, dv, ku, kv, nu, nv, pts, w = S
    P = [pts[(nu - 1 - i) * nv + j] for i in range(nu) for j in range(nv)]
    W = None if w is None else [w[(nu - 1 - i) * nv + j] for i in range(nu) for j in range(nv)]
    a, b = ku[0], ku[-1]
    K = [a + b - x for x in reversed(ku)]
    L = [[(a + b - u, v) for u, v in lp] for lp in loops]
    return (du, dv, K, list(kv), nu, nv, P, W), L


def shell_boolean(context, A, B, op):
    """A, B: the surface objects of two closed shells. Returns the result's surface objects."""
    from . import create_cage, rebuild_display, sc
    from .importing import TRIM_KEY
    from .surfedit import domain, sworld
    allpts = np.vstack([np.array(sworld(o)[6]) for o in A + B])
    size = float(np.linalg.norm(allpts.max(axis=0) - allpts.min(axis=0))) or 1.0
    bvh = {"A": _shell_bvh(A), "B": _shell_bvh(B)}
    keep_inside = {"UNION": (False, False), "INTERSECT": (True, True), "SUBTRACT": (False, True)}[op]
    lines = {o.name: [] for o in A + B}
    for fa in A:
        Sa = sworld(fa)
        for fb in B:
            for ch in sc.intersect_surfaces(Sa, sworld(fb), 40):
                lines[fa.name].append([(p, ua) for p, ua, _ub in ch])
                lines[fb.name].append([(p, ub) for p, _ua, ub in ch])
    result = []
    for group, obs, inside_wanted, other in (("A", A, keep_inside[0], "B"), ("B", B, keep_inside[1], "A")):
        for o in obs:
            S = sworld(o)
            (u0, u1), (v0, v1) = domain(S)
            size_uv = max(u1 - u0, v1 - v0)
            chains = [_dedup([uv for _p, uv in c], 1e-9 * size_uv) for c in _join(lines[o.name], 1e-5 * size)]
            chains = [piece for c in chains for piece in _split_jumps(c, 0.25 * size_uv) if len(piece) >= 2]
            # pieces along a degenerate edge (a pole: the whole edge is one point) are no cut
            dom = ((u0, u1), (v0, v1))
            chains = [c for c in chains if not _on_boundary(c, dom, 1e-6 * size_uv)]
            # pieces that meet in (u, v) (a closed chain cut at its start) belong together
            chains = [[uv for uv, _x in c] for c in _join([[(uv, uv) for uv in c] for c in chains], 1e-6 * size_uv)]
            regions = _regions(o, chains, size_uv)
            kept = []
            for outer, holes in regions:
                q = _point_in_region(outer, holes)
                if q is None:
                    continue
                p = sc.surface_eval(S, [tuple(map(float, q))])[0][0]
                if _inside(bvh[other], p, size) == inside_wanted:
                    kept.append((outer, holes))
            flip = op == "SUBTRACT" and group == "B"
            for k, (outer, holes) in enumerate(kept):
                loops = [list(outer)] + [list(h) for h in holes]
                Sk = S
                if flip:
                    Sk, loops = _reversed_u(S, loops)
                if k == 0 and not flip:
                    ob = o
                else:
                    ob = create_cage(f"{o.name}.{op.lower()}{k}", Sk, list(o.users_collection))
                ob[TRIM_KEY] = json.dumps({"loops": [[list(map(float, p)) for p in lp] for lp in loops]})
                rebuild_display(ob)
                result.append(ob)
            if not kept or flip:
                o["sc_bool_drop"] = 1
    return result


def _copies(context, obs):
    """Copies of a shell's surfaces (no history, not in the shell), for Keep Originals."""
    from .arrays import duplicate
    from .surfedit import _alias_copy_name
    from .surftools import BUILD_KEY
    out = []
    for o in obs:
        cp = duplicate(o)
        cp.name = _alias_copy_name(o.name)
        for key in (BUILD_KEY, "sc_shell"):
            if key in cp:
                del cp[key]
        o.select_set(False)
        out.append(cp)
    context.view_layer.update()
    return out


def _copy_coll_name(name):
    """Alias' name for a copy of a shell: name#2, name#3 ... (the first free collection name)."""
    base = name.split("#")[0] if "#" in name and name.rsplit("#", 1)[1].isdigit() else name
    k = 2
    while bpy.data.collections.get(f"{base}#{k}") is not None:
        k += 1
    return f"{base}#{k}"


class SURFCORE_OT_shell_boolean(bpy.types.Operator):
    """Shell Subtract / Intersect / Union (Alias): booleans of two closed shells (pick a surface of each shell;
    the first picked shell is the one subtracted from)"""
    bl_idname = "surfcore.shell_boolean"
    bl_label = "Shell Boolean"
    description = classmethod(tip)
    bl_options = {'REGISTER', 'UNDO'}
    op: EnumProperty(name="Operation", items=OPS, default="UNION")
    keep_originals: BoolProperty(name="Keep Originals", default=True,
                                 description="The two shells stay as they are; the result is a new shell named as a "
                                             "copy of the first (Alias default: sh_*_keep_orig 1)")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        from . import display_child, is_surface
        from .surftools import _pick_order
        context.view_layer.update()
        sel = [o for o in context.selected_objects if is_surface(o) and not o.get("sc_display")]
        order = {n: i for i, n in enumerate(_pick_order)}
        sel.sort(key=lambda o: order.get(o.name, -1))
        names = []
        for o in sel:
            n = o.get("sc_shell")
            if n and n not in names:
                names.append(n)
        if len(names) != 2:
            self.report({'INFO'}, "Shell boolean: pick a surface of each of two shells (Shell Stitch makes shells)")
            return {'CANCELLED'}
        A = [o for o in bpy.data.objects if o.get("sc_shell") == names[0] and not o.get("sc_display")]
        B = [o for o in bpy.data.objects if o.get("sc_shell") == names[1] and not o.get("sc_display")]
        if self.keep_originals:                     # Alias 2027.1: the operation runs on a copy of the first shell
            A, B = _copies(context, A), _copies(context, B)
        res = shell_boolean(context, A, B, self.op)
        if not res:
            for o in (A + B) if self.keep_originals else []:
                d = display_child(o)
                if d:
                    bpy.data.objects.remove(d)
                bpy.data.objects.remove(o)
            self.report({'WARNING'}, "Shell boolean: nothing is left")
            return {'CANCELLED'}
        # Alias names the result shell as a copy of the first one (cubeA -> cubeA#2, alias_check/SHELL_BOOLEAN_2027.md)
        coll = bpy.data.collections.new(_copy_coll_name(names[0]))
        context.scene.collection.children.link(coll)
        for o in res:
            for c in list(o.users_collection):
                c.objects.unlink(o)
            coll.objects.link(o)
            d = display_child(o)
            if d:
                for c in list(d.users_collection):
                    c.objects.unlink(d)
                coll.objects.link(d)
            o["sc_shell"] = coll.name
        for o in A + B:
            if o.get("sc_bool_drop") and o not in res:
                d = display_child(o)
                if d:
                    bpy.data.objects.remove(d)
                bpy.data.objects.remove(o)
        for n in names:
            c = bpy.data.collections.get(n)
            if c is not None and not c.objects:
                bpy.data.collections.remove(c)
        if not self.keep_originals and bpy.data.collections.get(names[0]) is None:
            coll.name = names[0]                    # the first shell itself became the result
            for o in res:
                o["sc_shell"] = coll.name
        for o in context.selected_objects:
            o.select_set(False)
        for o in res:
            o.select_set(True)
        context.view_layer.objects.active = res[0]
        from . import remember_selection
        remember_selection(context.view_layer)
        self.report({'INFO'}, f"Shell {self.op.title()}: '{coll.name}' with {len(res)} surfaces")
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_shell_boolean,)


def register():
    from .prompts import prepare                     # (waits for its picks)
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
