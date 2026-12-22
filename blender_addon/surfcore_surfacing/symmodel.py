# SPDX-License-Identifier: GPL-3.0-or-later
"""Object Edit > Symmetric Modeling and Symmetry Plane Align as Alias 2027.1 (alias_check/SYMMETRY_2027.md).

Symmetric Modeling makes a curve or a surface symmetric in itself across its layer's symmetry plane: the CVs of the first
half are kept, those of the other half become their mirror images, a middle CV (row) is projected onto the plane (Flip
Master Side: the other way round). Afterwards a moved CV moves its partner; the plane goes with the object.

Symmetry Plane Align puts the edge that was clicked onto the plane and the next CV row straight above it, each CV at the
height it had: tangent to the mirror half. Project For Position off: the edge stays, only the tangent changes. With
history the two rows keep together: moving one carries the other along the plane.

Both are links kept on the object itself (KEY, ALIGN_KEY, with the CVs they were last applied to in <key>_cv), applied
again by `enforce`, which the depsgraph handler calls before a changed object's display is rebuilt.
"""
import json

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty

KEY = "sc_symmodel"
ALIGN_KEY = "sc_symalign"
YELLOW = (1.0, 0.9, 0.1, 1.0)
BLUE = (0.25, 0.6, 1.0, 1.0)
PLANES = [("LAYER", "Layer", "The symmetry plane of the object's layer (Layer Symmetry > Set Symmetry Plane; Y = 0 when "
                             "none is set), as Alias"),
          ("X", "YZ plane (X = 0)", ""), ("Y", "XZ plane (Y = 0)", ""), ("Z", "XY plane (Z = 0)", "")]


# --------------------------------------------------------------------------- maths (world space, plain numpy)

def mirror(P, o, n):
    return P - 2.0 * ((P - o) @ n)[..., None] * n


def grid(shape):
    """CV indices as a (rows, columns) array; a curve has one column."""
    return np.arange(shape[0] * shape[1]).reshape(shape)


def halves(shape, direction, wrap=0):
    """(first half's CVs, their partners, the middle row) of the symmetry along U (or a curve) or V. `wrap`: rows that come
    again at the end in a closed direction (1: closed with clamped knots, the degree: periodic); the partners then go round
    the ring (row i with row wrap - 1 - i), so that it stays closed, and the rows that are their own partners lie on the plane
    (not compared with Alias)."""
    G = grid(shape)
    if direction == "V":
        G = G.T
    if wrap <= 0 or len(G) - wrap < 2:
        h = len(G) // 2
        return G[:h].ravel(), G[::-1][:h].ravel(), G[h] if len(G) % 2 else G[:0].ravel()
    n = len(G)
    m = n - wrap
    a, b, mid = [], [], []
    for i in range(m):
        s = (2 * i - (wrap - 1)) % (2 * m)
        if s in (0, m):
            mid += [G[i]] + ([G[i + m]] if i + m < n else [])
        elif s < m:
            j = (wrap - 1 - i) % m
            for c in [i] + ([i + m] if i + m < n else []):          # (every copy of a doubled row)
                for e in [j] + ([j + m] if j + m < n else []):
                    a.append(G[c])
                    b.append(G[e])
    cat = lambda rows: np.concatenate(rows) if rows else G[:0].ravel()
    return cat(a), cat(b), cat(mid)


def closed_wrap(deg, knots, P, shape, direction):
    """Rows that come again at the end of a closed direction (see halves): the degree for a periodic one, 1 when the first
    and last rows are the same with clamped knots, else 0."""
    from .wrapcv import _wraps
    count = shape[0] if direction == "U" else shape[1]
    if _wraps(deg, knots, count):
        return deg
    G = np.asarray(P, dtype=np.float64).reshape(*shape, 3)
    if direction == "V":
        G = G.transpose(1, 0, 2)
    size = float(np.ptp(G.reshape(-1, 3), axis=0).max()) or 1.0
    return 1 if count > 2 and float(np.abs(G[0] - G[-1]).max()) <= 1e-9 * size else 0


def auto_direction(P, shape, n):
    """The direction Alias mirrors a surface in: the one whose opposite CVs are nearest to facing each other across the
    plane (the smaller mean distance along it). 98 of 104 random surfaces as Alias; the others lie askew to the plane."""
    if shape[1] == 1:
        return "U"
    H = P.reshape(*shape, 3)
    flat = [D - (D @ n)[..., None] * n for D in (H - H[::-1], H - H[:, ::-1])]
    a, b = (float(np.linalg.norm(D, axis=2).mean()) for D in flat)
    return "U" if a < b else "V"


def symmetrize(P, shape, direction, side, o, n, wrap=0):
    """Symmetric CVs: the half `side` (0 the first) is kept, the other one mirrored, the middle row on the plane."""
    a, b, mid = halves(shape, direction, wrap)
    if side:
        a, b = b, a
    Q = np.array(P, dtype=np.float64)
    Q[b] = mirror(Q[a], o, n)
    Q[mid] -= ((Q[mid] - o) @ n)[:, None] * n
    return Q


def symmetric_knots(k, side):
    """Knots with the kept half's spacing on both halves."""
    d = np.diff(np.asarray(k, dtype=np.float64))
    i = np.arange(len(d))
    j = np.minimum(i, i[::-1]) if side == 0 else np.maximum(i, i[::-1])
    if np.allclose(d[j], d, rtol=0.0, atol=1e-12 * max(1.0, abs(k[-1] - k[0]))):
        return list(k)
    return list(map(float, np.r_[k[0], k[0] + np.cumsum(d[j])]))


def periodic_knots(k, deg, side):
    """The knots of a periodic direction with the kept half's spacing on both halves. The partner of row i is row deg - 1 - i, so the plane
    goes through the domain's start: the span there on one side is as long as the one on the other side. The range stays."""
    k = np.asarray(k, dtype=np.float64)
    d = np.diff(k)[deg:len(k) - deg - 1]                      # the spans of one turn
    h, r = len(d) // 2, d[::-1]
    q = np.r_[d[:len(d) - h], d[:h][::-1]] if side == 0 else np.r_[r[:len(d) - h], r[:h][::-1]][::-1]
    if np.allclose(q, d, rtol=0.0, atol=1e-12 * max(1.0, d.sum())):
        return list(map(float, k))
    q = q * (d.sum() / q.sum())
    n = len(q)
    turns = [q[i % n] for i in range(-deg, n + deg)]
    out = np.r_[0.0, np.cumsum(turns)]
    return list(map(float, out - out[deg] + k[deg]))


def edge_rows(shape, edge):
    """(edge CVs, the next row's CVs)."""
    G = grid(shape)
    if edge[0] == "V":
        G = G.T
    if edge[1] == "1":
        G = G[::-1]
    return G[0], G[1]


def align_rows(P, a, b, o, n, project):
    Q = np.array(P, dtype=np.float64)
    if project:
        Q[a] -= ((Q[a] - o) @ n)[:, None] * n
    Q[b] = Q[a] + ((Q[b] - Q[a]) @ n)[:, None] * n
    return Q


# --------------------------------------------------------------------------- objects

def shape_of(ob):
    from . import is_surface, surf_def
    if is_surface(ob):
        d = surf_def(ob)
        return d["nu"], d["nv"]
    from . import cage_points
    return len(cage_points(ob)), 1


def layer_plane(context, ob, plane="LAYER"):
    """(origin, unit normal, name) in world space: a picked construction plane, the layer's plane or X, Y, Z = 0."""
    if plane == "LAYER":
        for p in context.selected_objects:
            if p.get("sc_construction") == "PLANE":
                M = np.array(p.matrix_world, dtype=np.float64)
                return M[:3, 3], M[:3, 2] / np.linalg.norm(M[:3, 2]), p.name
        from .layersymm import SYMM_KEY
        plane = next((c[SYMM_KEY] for c in ob.users_collection if SYMM_KEY in c), "Y")
    n = np.zeros(3)
    n["XYZ".index(plane)] = 1.0
    return np.zeros(3), n, f"{plane} = 0"


def _plane_to_local(ob, o, n):
    M = np.array(ob.matrix_world, dtype=np.float64)
    Mi = np.linalg.inv(M)
    m = M[:3, :3].T @ n                                    # normals go with the inverse transpose
    return list(map(float, Mi[:3, :3] @ o + Mi[:3, 3])), list(map(float, m / np.linalg.norm(m)))


def _plane_to_world(ob, d):
    M = np.array(ob.matrix_world, dtype=np.float64)
    n = np.linalg.inv(M[:3, :3]).T @ np.array(d["normal"], dtype=np.float64)
    return M[:3, :3] @ np.array(d["origin"], dtype=np.float64) + M[:3, 3], n / np.linalg.norm(n)


def _write(ob, P):
    """The CVs (local space) into the cage, in Object or Edit Mode."""
    from . import CV_KEY, set_cage_points
    pts = [tuple(map(float, p)) for p in P]
    if ob.mode != 'EDIT':
        set_cage_points(ob, pts)
        return
    import bmesh
    bm = bmesh.from_edit_mesh(ob.data)
    if len(bm.verts) != len(pts):
        return
    bm.verts.ensure_lookup_table()
    ob[CV_KEY] = [c for p in pts for c in p]
    for v, p in zip(bm.verts, pts):
        if tuple(v.co) != p:
            v.co = p
    bmesh.update_edit_mesh(ob.data, loop_triangles=False, destructive=False)


def _remember(ob, key, data=None):
    from . import cage_points
    if data is not None:
        ob[key] = json.dumps(data)
    ob[key + "_cv"] = [c for p in cage_points(ob) for c in p]


def remove(ob, key=None):
    """Take the links off; True when there was one."""
    gone = False
    for k in (key,) if key else (KEY, ALIGN_KEY):
        for name in (k, k + "_cv"):
            if name in ob:
                del ob[name]
                gone = True
    return gone


def enforce(ob):
    """Apply the object's links after its CVs changed: the partners follow the CVs that moved. True when it wrote."""
    wrote = False
    for key in (KEY, ALIGN_KEY):
        if key in ob:
            wrote = _enforce(ob, key) or wrote
    return wrote


def _enforce(ob, key):
    from . import cage_points, to_local, to_world
    d = json.loads(ob[key])
    if key == ALIGN_KEY and not np.allclose(np.array(ob.matrix_world), np.array(d["matrix"]), rtol=0.0, atol=1e-6):
        remove(ob, key)                                     # the object was moved away from the plane (as Alias)
        return False
    shape = shape_of(ob)
    L = np.array(cage_points(ob), dtype=np.float64)
    last = np.array(ob.get(key + "_cv", ()), dtype=np.float64).reshape(-1, 3)
    o, n = _plane_to_world(ob, d)
    if len(last) != len(L) or list(shape) != list(d["shape"]):          # degree or spans changed
        W = np.array(to_world(ob, L), dtype=np.float64)
        size = float(np.ptp(W, axis=0).max()) or 1.0
        if key == KEY:
            good = symmetrize(W, shape, d["dir"], d["side"], o, n, _wrap_now(ob, W, shape, d["dir"]))
        else:
            good = align_rows(W, *edge_rows(shape, d["edge"]), o, n, False)
        if np.abs(good - W).max() > 1e-6 * size:
            remove(ob, key)
            return False
        _remember(ob, key, dict(d, shape=list(shape), wrap=_wrap_now(ob, W, shape, d["dir"])) if key == KEY else dict(d, shape=list(shape)))
        return False
    size = float(np.ptp(L, axis=0).max()) or 1.0
    moved = np.abs(L - last).max(axis=1) > 1e-12 * size
    if not moved.any():
        return False
    W0 = np.array(to_world(ob, L), dtype=np.float64)
    W, Q = W0.copy(), W0.copy()
    if key == KEY:
        a, b, mid = halves(shape, d["dir"], d.get("wrap", 0))
        if d["side"]:
            a, b = b, a
        if d.get("wrap", 0) == 1:                           # closed with clamped knots: the seam's row and its double stay together
            I = grid(shape) if d["dir"] == "U" else grid(shape).T
            r0, r1 = I[0], I[-1]
            lead = np.linalg.norm(L[r0] - last[r0], axis=1) >= np.linalg.norm(L[r1] - last[r1], axis=1)
            W[np.where(lead, r1, r0)] = W[np.where(lead, r0, r1)]
            moved[r0] = moved[r1] = moved[r0] | moved[r1]
            Q = W.copy()
        back = moved[b] & ~moved[a]                         # the other side was moved: it drives (Alias)
        fwd = moved[a]
        Q[b[fwd]] = mirror(W[a[fwd]], o, n)
        Q[a[back]] = mirror(W[b[back]], o, n)
        m = mid[moved[mid]]
        Q[m] -= ((Q[m] - o) @ n)[:, None] * n
    else:
        a, b = edge_rows(shape, d["edge"])
        back = moved[b] & ~moved[a]
        fwd = moved[a]
        Q[b[fwd]] = W[a[fwd]] + ((W[b[fwd]] - W[a[fwd]]) @ n)[:, None] * n
        Q[a[back]] = W[b[back]] + ((W[a[back]] - W[b[back]]) @ n)[:, None] * n
    ch = np.abs(Q - W0).max(axis=1) > 1e-12 * size
    if ch.any():
        L[ch] = np.array(to_local(ob, Q[ch]), dtype=np.float64)
        _write(ob, L)
    _remember(ob, key)
    return bool(ch.any())


def carry(ob, T, plane, reversed_u):
    """A copy of a symmetric object whose CVs were taken through the world transform `T` (4 x 4): its own plane goes with it.
    `plane`: the original's (origin, normal) in world space; `reversed_u`: its U was turned round. Symmetry Plane Align ends
    (the copy stands somewhere else)."""
    remove(ob, ALIGN_KEY)
    if KEY not in ob:
        return
    o, n = plane
    d = json.loads(ob[KEY])
    m = np.linalg.inv(T[:3, :3]).T @ n
    lo, ln = _plane_to_local(ob, T[:3, :3] @ o + T[:3, 3], m / np.linalg.norm(m))
    side = not d["side"] if reversed_u and d["dir"] == "U" else d["side"]
    _remember(ob, KEY, dict(d, origin=lo, normal=ln, side=side))


def plane_of(ob):
    """(origin, normal) of a symmetric object's plane in world space, None without one."""
    return _plane_to_world(ob, json.loads(ob[KEY])) if KEY in ob else None


def blocked(ob):
    """Why the object cannot take a link of its own, or None."""
    from . import BLEND_KEY, CORNER_KEY, LINK_KEY, SBLEND_KEY
    if "sc_cos" in ob:
        return "a curve on surface"
    if any(k in ob for k in ("sc_build", LINK_KEY, SBLEND_KEY, CORNER_KEY, BLEND_KEY)):
        return "it has construction history (it would be rebuilt from its inputs)"
    return None


def _picked(context):
    from .curveedit import picked_curves
    from .surfedit import picked_surfaces
    return picked_curves(context) + picked_surfaces(context)


def _store(ob, P, knots=None, weights=None):
    """World-space CVs (and knots, weights) into the object, its display and what is built from it."""
    from . import is_surface, rebuild_display, surface_tuple, to_local
    from .surftools import update_builds_using
    if is_surface(ob):
        from .degree_ui import write_surface
        s = list(surface_tuple(ob))
        if knots:
            s[2], s[3] = knots
        s[6], s[7] = to_local(ob, P), weights
        write_surface(ob, tuple(s))
        rebuild_display(ob)
    else:
        from .curves import curve_tuple, rebuild_display as show_curve, write_curve
        c = curve_tuple(ob)
        write_curve(ob, (c[0], knots or c[1], to_local(ob, P), None))
        show_curve(ob)
    update_builds_using(ob.name)


def make_symmetric(ob, o, n, side=0, direction="AUTO", show=True):
    """Symmetric Modeling on one object. Returns (largest CV move, was it symmetric already, direction)."""
    from . import is_surface, surface_tuple
    from .curves import curve_tuple
    shape = shape_of(ob)
    srf = is_surface(ob)
    S = surface_tuple(ob, world=True) if srf else curve_tuple(ob, world=True)
    P = np.array(S[6] if srf else S[2], dtype=np.float64)
    if len(P) < 2:
        raise ValueError("it has fewer than two CVs")
    if not srf:
        d = "U"
    elif direction == "AUTO":
        d = auto_direction(P, shape, n)
    else:
        d = direction
    wrap = 0
    if srf:
        wrap = closed_wrap(S[0], S[2], P, shape, "U") if d == "U" else closed_wrap(S[1], S[3], P, shape, "V")
    elif len(P) > 2:
        wrap = closed_wrap(S[0], S[1], P, shape, "U")
    Q = symmetrize(P, shape, d, side, o, n, wrap)
    w = None
    if srf:
        per = wrap > 1
        knots = (list(S[2]) if d == "V" else periodic_knots(S[2], S[0], side) if per else symmetric_knots(S[2], side),
                 list(S[3]) if d == "U" else periodic_knots(S[3], S[1], side) if per else symmetric_knots(S[3], side))
        if S[7] is not None:
            a, b, _mid = halves(shape, d, wrap)
            w = np.array(S[7], dtype=np.float64)
            w[a if side else b] = w[b if side else a]
            w = list(map(float, w))
        _move_trim(ob, (S[2], S[3]), knots)
    else:
        knots = periodic_knots(S[1], S[0], side) if wrap > 1 else symmetric_knots(S[1], side)
    _store(ob, Q, knots, w)
    lo, ln = _plane_to_local(ob, o, n)
    _remember(ob, KEY, {"dir": d, "side": side, "shape": list(shape), "origin": lo, "normal": ln, "show": bool(show), "wrap": wrap})
    off = float(np.linalg.norm(Q - P, axis=1).max())
    return off, off < 1e-9 * (float(np.ptp(P, axis=0).max()) or 1.0), d


def _wrap_now(ob, W, shape, direction):
    from . import is_surface, surf_def
    from .curves import curve_def
    if is_surface(ob):
        sd = surf_def(ob)
        return closed_wrap(sd["du"], sd["ku"], W, shape, "U") if direction == "U" else closed_wrap(sd["dv"], sd["kv"], W, shape, "V")
    cd = curve_def(ob)
    return closed_wrap(cd["degree"], cd["knots"], W, shape, "U") if len(W) > 2 else 0


def _move_trim(ob, old, new):
    """A trim follows knots that moved (its uv points stay at their place inside their span)."""
    from .importing import TRIM_KEY
    if TRIM_KEY not in ob or (list(old[0]) == list(new[0]) and list(old[1]) == list(new[1])):
        return
    t = json.loads(ob[TRIM_KEY])
    f = [lambda x, a=np.unique(o), b=np.unique(q): float(np.interp(x, a, b)) for o, q in zip(old, new)]
    t["loops"] = [[(f[0](p[0]), f[1](p[1])) for p in lp] for lp in t["loops"]]
    ob[TRIM_KEY] = json.dumps(t)


def clicked_edge(ob, o, n):
    """The edge Alias aligns: the one nearest the pick click; without a click the one nearest the plane."""
    from . import is_surface, sc, surface_tuple
    from .curves import curve_tuple
    from .surftools import _pick_where
    at = _pick_where.get(ob.name)
    if not is_surface(ob):
        c = curve_tuple(ob, world=True)
        E = {"U0": np.array([c[2][0]], float), "U1": np.array([c[2][-1]], float)}
    else:
        S = surface_tuple(ob, world=True)
        du, dv, ku, kv = S[:4]
        u0, u1, v0, v1 = ku[du], ku[-du - 1], kv[dv], kv[-dv - 1]
        t = np.linspace(0.0, 1.0, 33)
        uv = {"U0": [(u0, v0 + (v1 - v0) * x) for x in t], "U1": [(u1, v0 + (v1 - v0) * x) for x in t],
              "V0": [(u0 + (u1 - u0) * x, v0) for x in t], "V1": [(u0 + (u1 - u0) * x, v1) for x in t]}
        E = {e: np.array(sc.surface_eval(S, q)[0], dtype=np.float64) for e, q in uv.items()}
    if at is not None:
        q = np.array(at, dtype=np.float64)

        def far(X):
            if len(X) == 1:
                return float(np.linalg.norm(X[0] - q))
            A, D = X[:-1], np.diff(X, axis=0)
            s = np.clip(((q - A) * D).sum(1) / np.maximum((D * D).sum(1), 1e-300), 0.0, 1.0)
            return float(np.linalg.norm(A + s[:, None] * D - q, axis=1).min())
        return min(E, key=lambda e: far(E[e]))
    return min(E, key=lambda e: float(np.abs((E[e] - o) @ n).mean()))


def align_to_plane(ob, o, n, project=True, edge=None, history=True):
    """Symmetry Plane Align on one object. Returns (largest CV move, the edge)."""
    from . import is_surface, surface_tuple
    from .curves import curve_tuple
    srf = is_surface(ob)
    shape = shape_of(ob)
    edge = edge or clicked_edge(ob, o, n)
    S = surface_tuple(ob, world=True) if srf else curve_tuple(ob, world=True)
    P = np.array(S[6] if srf else S[2], dtype=np.float64)
    Q = align_rows(P, *edge_rows(shape, edge), o, n, project)
    _store(ob, Q, None, S[7] if srf else None)
    remove(ob, ALIGN_KEY)
    if history:
        lo, ln = _plane_to_local(ob, o, n)
        _remember(ob, ALIGN_KEY, {"edge": edge, "shape": list(shape), "origin": lo, "normal": ln,
                                  "matrix": [list(map(float, r)) for r in ob.matrix_world]})
    return float(np.linalg.norm(Q - P, axis=1).max()), edge


# --------------------------------------------------------------------------- tools

class _Symm:
    bl_options = {'REGISTER', 'UNDO'}
    plane: EnumProperty(name="Plane", items=PLANES, default="LAYER",
                        description="The symmetry plane; a construction plane among the picks takes its place")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def run(self, context, fn):
        obs = _picked(context)
        if not obs:
            self.report({'INFO'}, f"{self.bl_label}: pick curves or surfaces")
            return []
        done = []
        for ob in obs:
            why = blocked(ob)
            if why:
                self.report({'WARNING'}, f"{ob.name}: {why}")
                continue
            o, n, name = layer_plane(context, ob, self.plane)
            try:
                done.append((ob, name, fn(ob, o, n)))
            except (ValueError, np.linalg.LinAlgError) as e:
                self.report({'WARNING'}, f"{ob.name}: {e}")
        return done


class SURFCORE_OT_symmetric_modeling(_Symm, bpy.types.Operator):
    """Symmetric Modeling: make the picked curves and surfaces symmetric across their layer's symmetry plane. The first
    half drives; afterwards a moved CV moves its partner on the other side. Freeze (remove history) ends it"""
    bl_idname = "surfcore.symmetric_modeling"
    bl_label = "Symmetric Modeling"
    flip: BoolProperty(name="Flip Master Side", default=False, options={'SKIP_SAVE'},
                       description="The other half is kept and the first one becomes its mirror image")
    direction: EnumProperty(name="Surface Direction", default="AUTO", options={'SKIP_SAVE'}, items=[
        ("AUTO", "Auto", "The direction that runs across the plane (Alias)"),
        ("U", "U", "Opposite U rows are partners"), ("V", "V", "Opposite V rows are partners")])
    show_plane: BoolProperty(name="Show Plane", default=True,
                             description="Draw the symmetry plane of picked symmetric objects (Alias' default)")

    def execute(self, context):
        from .units import mm_per_unit
        done = self.run(context, lambda ob, o, n: make_symmetric(ob, o, n, int(self.flip), self.direction, self.show_plane))
        if not done:
            return {'CANCELLED'}
        mm = mm_per_unit(context.scene)
        if len(done) == 1 and done[0][2][1]:
            self.report({'INFO'}, f"Symmetric Modeling: {done[0][0].name} was symmetric across {done[0][1]} already; its "
                                  "CVs now move in pairs")
        else:
            self.report({'INFO'}, f"Symmetric Modeling: {len(done)} object(s), across {done[0][1]}; largest CV move "
                                  f"{max(r[0] for _o, _n, r in done) * mm:.4g} mm")
        return {'FINISHED'}


class SURFCORE_OT_symmetry_align(_Symm, bpy.types.Operator):
    """Symmetry Plane Align: put the edge (or curve end) nearest the click onto the symmetry plane, with its tangent
    straight across it, so that it is smooth with its mirror half"""
    bl_idname = "surfcore.symmetry_align"
    bl_label = "Symmetry Plane Align"
    project_for_position: BoolProperty(
        name="Project For Position", default=True,
        description="The edge is put on the symmetry plane (position and tangent continuous with the mirror half, "
                    "Alias' default); off: only the tangent is made continuous, the edge stays where it is")
    edge: EnumProperty(name="Edge", default="AUTO", options={'SKIP_SAVE'}, items=[
        ("AUTO", "Clicked", "The edge nearest the pick click (picked another way: the one nearest the plane)"),
        ("U0", "U start", "The first edge in U, or a curve's start"), ("U1", "U end", "The last edge in U, or a curve's end"),
        ("V0", "V start", "The first edge in V"), ("V1", "V end", "The last edge in V")])
    create_history: BoolProperty(name="Create History", default=True,
                                 description="Moving the edge's CVs or the next row later carries the other along, so the "
                                             "tangent stays across the plane (as Alias)")

    def execute(self, context):
        from . import is_surface
        from .units import mm_per_unit

        def fn(ob, o, n):
            e = None if self.edge == "AUTO" or (self.edge[0] == "V" and not is_surface(ob)) else self.edge
            return align_to_plane(ob, o, n, self.project_for_position, e, self.create_history)
        done = self.run(context, fn)
        if not done:
            return {'CANCELLED'}
        self.report({'INFO'}, "Symmetry Plane Align: maximum distance a CV was moved: "
                              f"{max(r[0] for _o, _n, r in done) * mm_per_unit(context.scene):.6g} mm")
        return {'FINISHED'}


# --------------------------------------------------------------------------- the plane and the partners in the view

_draw = {"handler": None}


def plane_outline(P, o, n):
    """Corners of the drawn plane: around the CVs' middle, a little larger than they are."""
    c = P.mean(axis=0)
    c = c - ((c - o) @ n) * n
    a = np.eye(3)[int(np.argmin(np.abs(n)))]
    u = np.cross(n, a)
    u /= np.linalg.norm(u)
    v = np.cross(n, u)
    D = P - c
    r = 0.6 * float(np.linalg.norm(P - P.mean(axis=0), axis=1).max())
    ru, rv = (max(1.15 * float(np.abs(D @ q).max()), r) for q in (u, v))
    return [c + s * ru * u + t * rv * v for s, t in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def _draw_view():
    ctx = bpy.context
    try:
        obs = [o for o in (ctx.objects_in_mode if ctx.mode == 'EDIT_MESH' else ctx.selected_objects) if KEY in o]
    except (AttributeError, ReferenceError):
        return
    if not obs:
        return
    import bmesh
    import gpu
    from gpu_extras.batch import batch_for_shader
    from . import cage_points, to_world
    gpu.state.blend_set('ALPHA')
    gpu.state.depth_test_set('NONE')
    for ob in obs:
        try:
            d = json.loads(ob[KEY])
            P = np.array(to_world(ob, cage_points(ob)), dtype=np.float64)
            o, n = _plane_to_world(ob, d)
        except (ValueError, KeyError, np.linalg.LinAlgError):
            continue
        if d.get("show", True) and len(P):
            q = plane_outline(P, o, n)
            sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
            vp = gpu.state.viewport_get()
            sh.uniform_float("viewportSize", (vp[2], vp[3]))
            sh.uniform_float("lineWidth", 2.0)
            sh.uniform_float("color", YELLOW)
            pos = [tuple(map(float, q[i % 4])) for k in range(4) for i in (k, k + 1)]
            batch_for_shader(sh, 'LINES', {"pos": pos}).draw(sh)
        if ob.mode == 'EDIT' and len(P) == d["shape"][0] * d["shape"][1]:
            a, b, _mid = halves(d["shape"], d["dir"], d.get("wrap", 0))
            bm = bmesh.from_edit_mesh(ob.data)
            bm.verts.ensure_lookup_table()
            sel = np.array([v.select for v in bm.verts])
            if len(sel) == len(P):
                mates = np.r_[b[sel[a] & ~sel[b]], a[sel[b] & ~sel[a]]]
                if len(mates):
                    sh = gpu.shader.from_builtin('POINT_UNIFORM_COLOR')
                    gpu.state.point_size_set(10.0)
                    sh.uniform_float("color", BLUE)
                    batch_for_shader(sh, 'POINTS', {"pos": [tuple(map(float, P[i])) for i in mates]}).draw(sh)
                    gpu.state.point_size_set(1.0)
    gpu.state.blend_set('NONE')


CLASSES = (SURFCORE_OT_symmetric_modeling, SURFCORE_OT_symmetry_align)


def register():
    from . import prompts
    for c in CLASSES:
        prompts.prepare(c)
        bpy.utils.register_class(c)
    if not bpy.app.background:
        _draw["handler"] = bpy.types.SpaceView3D.draw_handler_add(_draw_view, (), 'WINDOW', 'POST_VIEW')


def unregister():
    if _draw["handler"] is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_draw["handler"], 'WINDOW')
        _draw["handler"] = None
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
