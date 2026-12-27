# SPDX-License-Identifier: GPL-3.0-or-later
"""Shell Subtract / Intersect / Union (Alias Surface Edit palette, Shells): booleans of two closed shells.

Every surface of one shell is intersected with every surface of the other (surfedit.intersection_curves); on each surface
these lines and its trim loops together bound its regions (trimregions.Regions, as Trim Surface); each region is kept or dropped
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
def _shell_bvh(obs, mid):
    """BVH tree of the shell's display meshes in world space, measured from `mid`: Blender's trees hold single precision, 5 m from the
    origin a ray's step past a hit was lost and the same side was counted again and again."""
    from . import display_child
    verts, polys = [], []
    dg = bpy.context.evaluated_depsgraph_get()
    for o in obs:
        d = display_child(o) or o
        ev = d.evaluated_get(dg)
        me = ev.to_mesh()
        M = d.matrix_world
        base = len(verts)
        verts += [M @ v.co - mid for v in me.vertices]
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


def _on_boundary(line, dom, eps):
    """Does the uv polyline lie entirely on one edge of the domain?"""
    (u0, u1), (v0, v1) = dom
    P = np.asarray(line, dtype=np.float64)
    return any(np.all(np.abs(P[:, k] - x) < eps) for k, x in ((0, u0), (0, u1), (1, v0), (1, v1)))


def _edge_points(S, loops, n=400):
    """The trim loops of a face as dense closed lines, their corners kept: [points in space]."""
    from . import sc
    out = []
    for lp in loops:
        P = np.array([p[:2] for p in lp], dtype=np.float64)
        m = max(1, -(-n // len(P)))
        D = np.roll(P, -1, axis=0) - P
        uv = (P[:, None] + D[:, None] * (np.arange(m) / m)[None, :, None]).reshape(-1, 2)
        out.append(np.array(sc.surface_eval(S, [tuple(q) for q in uv.tolist()])[0], dtype=np.float64))
    return out


def _lying_on(S, box, rings, tol):
    """The stretches of the closed lines `rings` that lie on the surface S: (u, v) polylines."""
    from . import sc
    out = []
    for ring in rings:
        near = np.all((ring >= box[0] - tol) & (ring <= box[1] + tol), axis=1)
        if near.sum() < 2:
            continue
        uv = [None] * len(ring)
        for i in np.flatnonzero(near):
            u, v, d = sc.surface_closest(S, tuple(map(float, ring[i])))
            if d <= tol:
                uv[i] = (u, v)
        on = np.flatnonzero([q is not None for q in uv])        # (a pole is an edge without length: no line)
        if len(on) < 2 or np.linalg.norm(np.ptp(ring[on], axis=0)) < 4.0 * tol:
            continue
        n, off = len(ring), [i for i, q in enumerate(uv) if q is None]
        if not off:
            out.append(uv + uv[:1])
            continue
        run = []
        for i in range(off[0] + 1, off[0] + n + 1):
            if uv[i % n] is not None:
                run.append(uv[i % n])
            else:
                if len(run) > 1:
                    out.append(run)
                run = []
    return out


def _along(P, rings, tol):
    """Do all points P lie within tol of the lines `rings`?"""
    if not rings:
        return False
    A, B = np.concatenate([r[:-1] for r in rings]), np.concatenate([r[1:] for r in rings])
    D = B - A
    q = np.maximum((D * D).sum(axis=1), 1e-300)
    for p in P[::max(1, len(P) // 40)]:
        t = np.clip(((p - A) * D).sum(axis=1) / q, 0.0, 1.0)
        if np.linalg.norm(A + t[:, None] * D - p, axis=1).min() > tol:
            return False
    return True


def _tangent(Sa, Sb, part):
    """Does an intersection line only run where the two surfaces lie in one another? (No line then: the edges bound the common area.)"""
    from . import sc
    pick = [part[i] for i in np.linspace(0, len(part) - 1, 7).astype(int)]
    na, nb = (np.array(sc.surface_eval(S, [tuple(map(float, p[m])) for p in pick])[1]) for S, m in ((Sa, 1), (Sb, 2)))
    return float(np.median(np.linalg.norm(np.cross(na, nb), axis=1))) < 1e-5


def _reversed_u(S, loops):
    """The surface turned around (u reversed) and its uv loops mirrored to match."""
    du, dv, ku, kv, nu, nv, pts, w = S
    P = [pts[(nu - 1 - i) * nv + j] for i in range(nu) for j in range(nv)]
    W = None if w is None else [w[(nu - 1 - i) * nv + j] for i in range(nu) for j in range(nv)]
    a, b = ku[0], ku[-1]
    K = [a + b - x for x in reversed(ku)]
    L = [[(a + b - u, v) for u, v in lp] for lp in loops]
    return (du, dv, K, list(kv), nu, nv, P, W), L


def open_share(obs):
    """How far surfaces are from enclosing a volume, measured on their display meshes: for a closed skin with its normals outwards the integral
    of x n^T over the area is the volume times the unit matrix. (largest difference from that as a share of area x size, volume)."""
    from . import display_child
    T = []
    for o in obs:
        d = display_child(o)
        if d is None:
            continue
        me, M = d.data, np.array(d.matrix_world, dtype=np.float64)
        me.calc_loop_triangles()
        V, t = np.empty(3 * len(me.vertices)), np.empty(3 * len(me.loop_triangles), dtype=np.int64)
        me.vertices.foreach_get("co", V)
        me.loop_triangles.foreach_get("vertices", t)
        T.append((V.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3])[t.reshape(-1, 3)])
    if not T:
        return 1.0, 0.0
    T = np.concatenate(T)
    lo, hi = T.min(axis=(0, 1)), T.max(axis=(0, 1))
    T = T - 0.5 * (lo + hi)
    n = 0.5 * np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    X = T.mean(axis=1).T @ n
    vol = float(np.trace(X)) / 3.0
    off = max(float(np.abs(X - vol * np.eye(3)).max()), 0.5 * float(np.linalg.norm(hi - lo) * np.linalg.norm(n.sum(axis=0))))
    return off / max(float(np.linalg.norm(n, axis=1).sum() * np.linalg.norm(hi - lo)), 1e-300), vol


OPEN = 2e-3             # open_share over this: something is missing or doubled


def shell_boolean(context, A, B, op):
    """A, B: the surface objects of two closed shells. Returns the result's surface objects."""
    from . import create_cage, rebuild_display, sc
    from .importing import TRIM_KEY, trim_regions
    from .surfedit import current_loops, domain, intersection_curves, sworld
    from .trimregions import Regions, signed_area
    tol = max(float(getattr(context.scene, "surfcore_tol_position", 1e-5)), 1e-9)
    allpts = np.vstack([np.array(sworld(o)[6]) for o in A + B])
    lo, hi = allpts.min(axis=0), allpts.max(axis=0)
    size, mid = float(np.linalg.norm(hi - lo)) or 1.0, Vector(0.5 * (lo + hi))
    bvh = {"A": _shell_bvh(A, mid), "B": _shell_bvh(B, mid)}
    keep_inside = {"UNION": (False, False), "INTERSECT": (True, True), "SUBTRACT": (False, True)}[op]
    lines, info = {o.name: [] for o in A + B}, {}           # info: (surface, its box, its edges in space, its loops)
    for o in A + B:
        S, L = sworld(o), current_loops(o)
        P = np.asarray(S[6], dtype=np.float64)
        info[o.name] = (S, (P.min(axis=0), P.max(axis=0)), _edge_points(S, L), [[tuple(map(float, p[:2])) for p in lp] for lp in L])
    for fa in A:
        Sa = sworld(fa)
        for fb in B:                                # as Trim Surface: the lines' ends exactly on the surfaces' and trims' edges
            Sb = sworld(fb)
            faces = [(m, current_loops(o), domain(S)) for m, S, o in ((1, Sa, fa), (2, Sb, fb)) if TRIM_KEY in o]
            # where an edge of one face lies on the other face, that edge is the line; the intersection runs to and fro there
            edge = {fa.name: _lying_on(Sa, info[fa.name][1], info[fb.name][2], tol), fb.name: _lying_on(Sb, info[fb.name][1], info[fa.name][2], tol)}
            for o, S, m, got in zip((fa, fb), (Sa, Sb), (1, 2), intersection_curves(Sa, Sb, 40, tol, faces)):
                rings = [np.array(sc.surface_eval(S, [tuple(map(float, q)) for q in e])[0]) for e in edge[o.name]]
                lines[o.name] += edge[o.name] + [[p[m] for p in part] for _pts, part in got
                                                 if not _tangent(Sa, Sb, part) and not _along(np.array([p[0] for p in part]), rings, 3.0 * tol)]
    result = []

    def lies_in(p, n, others):
        """Where the point p (normal n) lies on a face of the other shell: 1 with the normals the same way, -1 opposite, 0 not on it."""
        for o in others:
            S, (lo_, hi_) = info[o.name][0], info[o.name][1]
            if np.all(p >= lo_ - tol) and np.all(p <= hi_ + tol):
                u, v, _q, d = sc.face_closest_many(S, info[o.name][3], [tuple(map(float, p))])[0][:4]
                if d <= tol:
                    c = float(np.dot(n, sc.surface_eval(S, [(u, v)])[1][0]))
                    if abs(c) > 0.99:
                        return 1 if c > 0.0 else -1
        return 0
    for group, obs, inside_wanted, other in (("A", A, keep_inside[0], "B"), ("B", B, keep_inside[1], "A")):
        for o in obs:
            S = sworld(o)
            dom = domain(S)
            size_uv = max(b - a for a, b in dom)
            # pieces along a degenerate edge (a pole: the whole edge is one point) are no cut
            cuts = [c for c in lines[o.name] if len(c) >= 2 and not _on_boundary(c, dom, 1e-6 * size_uv)]
            R = Regions(current_loops(o), cuts, dom)
            keep = []
            for f in R.faces():
                (p,), (n,) = sc.surface_eval(S, [tuple(map(float, R.middle_uv(f)))])
                on = lies_in(np.array(p), n, B if group == "A" else A)
                if on:          # in a face of the other shell: once in the result, or not at all where the two solids lie back to back
                    stays = group == "A" and (on > 0) == (op != "SUBTRACT")
                else:
                    stays = _inside(bvh[other], Vector(p) - mid, size) == inside_wanted
                if stays:
                    keep.append(f)
            whole = len(keep) == len(R.faces())             # not cut, or both sides stay
            if whole:
                kept = trim_regions(current_loops(o))
            else:
                kept = trim_regions([lp for lp in R.boundary(keep) if abs(signed_area(R._n(lp))) > 1e-10]) if keep else []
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
                if not whole or TRIM_KEY in o:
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
        said = []                                   # what is wrong with the shells picked, else with the result
        for n, obs in zip(names, (A, B)):
            off, vol = open_share(obs)
            if off > OPEN:
                said.append(f"'{n}' is not closed, or its normals do not all point out")
            elif vol < 0.0:
                said.append(f"the normals of '{n}' point in (they should point out)")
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
        if not said and open_share(res)[0] > OPEN:
            said.append("the result is not closed: the two shells touch in a way that is not resolved")
        self.report({'WARNING'} if said else {'INFO'}, f"Shell {self.op.title()}: '{coll.name}' with {len(res)} surfaces"
                    + "".join("; " + x for x in said))
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_shell_boolean,)


def register():
    from .prompts import prepare                     # (waits for its picks)
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
