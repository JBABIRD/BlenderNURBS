# SPDX-License-Identifier: GPL-3.0-or-later
"""Object Edit > Lattice Rig, after Alias 2027 (its toolbox: Lattice Rig, Toggle Lattice Engage State, Split Lattice
Edge, Delete Lattice Edge, Revert, Commit).

Alias' help: the lattice is "initialized as a bounding box enclosing the selected geometry" ("a simple box slightly
larger than the target geometry") and always starts disengaged (dashed lines: changing the lattice does not change the
targets). Splitting adds segments "like a belt wrapped around the lattice box" (only while disengaged); Delete Lattice
Edge removes them. Engaged (solid lines), moving lattice points changes the enclosed targets: "everything that is
inside the lattice is modified", "everything that is outside the lattice remains unchanged"; lattice parts that meet
the targets are locked (red; they cannot be picked once engaged). Alias' help names a Scale Tangent, 2027.1's window has
none. Revert restores the original geometry, Commit keeps the
new one and ends the rig.

Here the lattice is a mesh object ("Lattice Rig", key sc_lattice): its vertices are the lattice points, moved with
Blender's tools in Edit Mode (G, the Surfcore Move tool, typed values). The deformation (engaged):

    a free-form deformation as in Alias 2027.1 (alias_check/LATTICE_RIG_2027.md): the lattice points are the control
    points of a trivariate B-spline, along each direction linear with 2 points, quadratic (clamped, uniform knots)
    with 3 or more; every target point inside gets its parameters in the lattice as it was when engaged (Newton) and
    moves with the lattice. Where a target crosses an end face of the lattice, that face is locked and the targets come
    to rest before it, without a kink (end_ease, measured in Alias 2027.1 for 2 points along the crossing direction).

When engaged the targets are raised to Minimum Degree and split to Minimum Spans (Alias' NURBS Control; its
defaults are not known, here 3 and 4) and then refitted after every change as Alias does (conformrig.mapped_surface; rational
targets: their CVs deformed). The lattice object's origin is its pivot (green), the point about which the Scale tool scales its
points, at the start in the lattice's middle; Center Lattice Pivot puts it to the middle of the picked points, with none picked back
to the lattice's middle. Lattice Clear Selection unpicks the points. After Revert or Commit (from the palette) the tool asks for new
targets, as recorded.

Control Options and Lattice Rig Options (Alias help, Lattice Rig; scene settings, drawn with the tool's options and at the top of the
Surfacing sidebar while a lattice is active): Auto Update (on: every change of the lattice updates the targets; off: they wait for Go),
Mesh Output (Commit gives the targets' surfaces as meshes, tessellated with NURBS to Mesh's defaults), Show Original Geometry (the
targets as they were before the rig, drawn instead of the changed ones), Show All Geometry (both). Not compared with Alias: the look
of the original geometry (grey lines: curves, and isoparms of the surfaces).

Not built: Fitting Objective / Effort (Alias' help names Hull Shape (Explicit) / Accurate (Adaptive) and Low / Medium / High / Custom,
not what they change in the fit), Show Labels and Preview Size (not in Alias' help, defaults not recorded), Split's preview (green
lines moved before Accept Split: an interactive step not recorded; Split Lattice Edge takes its position as an option), Show Pick
Mask (the help says only that it is usable when first entering the rig), Apply Trim-Shrink to Output, the light proxy shown while
dragging, and alignment to a construction plane.
"""
import json

import bpy
import gpu
import numpy as np
from bpy.props import EnumProperty, FloatProperty, IntProperty
from gpu_extras.batch import batch_for_shader
from .nametable import drawn_in_scene, in_scene
from .tips import tip

KEY = "sc_lattice"
PAD = 0.005                   # "slightly larger": 0.5 % of the longest side all round (Alias 2027.1: 0.41 of 80 mm)
DIRS = [("U", "U", "the lattice's first direction (along X when made)"),
        ("V", "V", "the lattice's second direction (along Y when made)"),
        ("W", "W", "the lattice's third direction (along Z when made)")]
LOCK_RGBA = (1.0, 0.15, 0.1, 1.0)
LINE_RGBA = (0.95, 0.75, 0.2, 1.0)
PIVOT_RGBA = (0.2, 0.9, 0.3, 1.0)
ORIG_RGBA = (0.6, 0.6, 0.6, 0.8)


_parsed = {}


def _data_cached(ob):
    """data(ob) for drawing: parsed again only when the stored text changes."""
    raw = ob[KEY]
    hit = _parsed.get(ob.name)
    if hit is None or hit[0] is not raw and hit[0] != raw:
        hit = (raw, json.loads(raw))
        _parsed[ob.name] = hit
    return hit[1]


def is_lattice(ob):
    return ob is not None and ob.type == 'MESH' and KEY in ob


def data(ob):
    return json.loads(ob[KEY])


def _save(ob, d):
    ob[KEY] = json.dumps(d)


def current(context):
    """The lattice the toolbox acts on: the active object if it is one, else the only / newest lattice."""
    ob = context.view_layer.objects.active
    if is_lattice(ob):
        return ob
    ls = [o for o in in_scene(context.scene, KEY) if is_lattice(o)]
    return ls[-1] if ls else None


# --------------------------------------------------------------------------- the lattice mesh

def grid_edges(dims):
    nx, ny, nz = dims
    idx = lambda i, j, k: i + nx * (j + ny * k)
    E = []
    for k in range(nz):
        for j in range(ny):
            for i in range(nx):
                if i + 1 < nx:
                    E.append((idx(i, j, k), idx(i + 1, j, k)))
                if j + 1 < ny:
                    E.append((idx(i, j, k), idx(i, j + 1, k)))
                if k + 1 < nz:
                    E.append((idx(i, j, k), idx(i, j, k + 1)))
    return E


def box_points(lo, hi, dims):
    xs = [np.linspace(lo[a], hi[a], dims[a]) for a in range(3)]
    return np.array([(xs[0][i], xs[1][j], xs[2][k])
                     for k in range(dims[2]) for j in range(dims[1]) for i in range(dims[0])], dtype=float)


def points(ob):
    """World positions of the lattice points (from the edit mesh while in Edit Mode)."""
    mw = np.array(ob.matrix_world, dtype=float)
    if ob.mode == 'EDIT':
        import bmesh
        bm = bmesh.from_edit_mesh(ob.data)
        bm.verts.ensure_lookup_table()
        co = np.array([tuple(v.co) for v in bm.verts], dtype=float)
    else:
        co = np.empty(len(ob.data.vertices) * 3)
        ob.data.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
    return co @ mw[:3, :3].T + mw[:3, 3]


def set_mesh(ob, P, dims, pivot=None):
    """Replace the lattice mesh by points P (world) on a dims grid; pivot: the object's origin (None: it stays)."""
    from mathutils import Matrix
    me = ob.data
    if ob.mode == 'EDIT':
        bpy.ops.object.mode_set(mode='OBJECT')
    M = Matrix.Translation(ob.matrix_world.translation if pivot is None else tuple(map(float, pivot)))
    c = np.array(M.translation)                  # (as stored, in single precision)
    me.clear_geometry()
    me.from_pydata([tuple(map(float, p)) for p in np.asarray(P, dtype=float) - c], grid_edges(dims), [])
    me.update()
    ob.matrix_world = M


def middle(P):
    return (P.min(axis=0) + P.max(axis=0)) / 2


def picked_points(ob):
    """The indices of the lattice points picked in Edit Mode."""
    if ob.mode != 'EDIT':
        return []
    import bmesh
    return [v.index for v in bmesh.from_edit_mesh(ob.data).verts if v.select and not v.hide]


def set_pivot(ob, p):
    """The lattice's pivot (the object's origin) to the world point p; the lattice points stay."""
    from mathutils import Matrix, Vector
    M = ob.matrix_world.copy()
    N = Matrix.Translation(Vector(tuple(map(float, p))) - M.translation) @ M
    T = N.inverted() @ M
    if ob.mode == 'EDIT':
        import bmesh
        bm = bmesh.from_edit_mesh(ob.data)
        bm.transform(T)
        bmesh.update_edit_mesh(ob.data)
    else:
        ob.data.transform(T)
        ob.data.update()
    ob.matrix_world = N


# --------------------------------------------------------------------------- the deformation

def _trilinear(R, dims, s):
    """Points and Jacobians of the piecewise trilinear lattice map at lattice coordinates s (m x 3); extrapolated
    beyond the ends from the end cells."""
    nx, ny, nz = dims
    G = R.reshape(nz, ny, nx, 3)
    n = np.array([nx, ny, nz])
    c = np.clip(np.floor(s), 0, n - 2).astype(int)
    f = s - c
    P = np.zeros((len(s), 3))
    J = np.zeros((len(s), 3, 3))
    for dk in (0, 1):
        for dj in (0, 1):
            for di in (0, 1):
                g = G[c[:, 2] + dk, c[:, 1] + dj, c[:, 0] + di]
                wx = f[:, 0] if di else 1 - f[:, 0]
                wy = f[:, 1] if dj else 1 - f[:, 1]
                wz = f[:, 2] if dk else 1 - f[:, 2]
                P += (wx * wy * wz)[:, None] * g
                J[:, :, 0] += ((1 if di else -1) * wy * wz)[:, None] * g
                J[:, :, 1] += (wx * (1 if dj else -1) * wz)[:, None] * g
                J[:, :, 2] += (wx * wy * (1 if dk else -1))[:, None] * g
    return P, J


def coords(R, dims, X, iters=40):
    """Lattice coordinates (s, t, u) of the points X in the rest lattice R (Newton on the trilinear map)."""
    lo, hi = R.min(0), R.max(0)
    n = np.array(dims, dtype=float)
    s = (X - lo) / np.where(hi - lo > 0, hi - lo, 1.0) * (n - 1)
    for _ in range(iters):
        P, J = _trilinear(R, dims, s)
        r = X - P
        try:
            ds = np.linalg.solve(J, r[:, :, None])[:, :, 0]
        except np.linalg.LinAlgError:
            ds = np.einsum("mij,mj->mi", np.linalg.pinv(J), r)
        s = s + np.clip(ds, -1.0, 1.0)
        if float(np.abs(ds).max(initial=0.0)) < 1e-12:
            break
    return s


REST = (0.484, 0.871)         # fitted to Alias' strip (alias_check/LATTICE_RIG_2027.md), to about 0.02


def end_ease(x, n):
    """The parameter x (0 .. 1) of a lattice direction with n points, changed so that the deformation ends at rest at a locked
    face at 1. Two points: as Alias 2027.1, even up to REST[0] of the length, then a parabola that has slope 0 at REST[1]; there the
    face's value is reached and stays. More points (not measured): only the last interval, by a cubic with slope 0 at the face."""
    x = np.asarray(x, dtype=float)
    if n == 2:
        a, b = REST
        m = (a + b) / 2                                       # the even part alone would end here
        return np.where(x < a, x / m, np.where(x < b, 1.0 - (b - np.minimum(x, b)) ** 2 / (2 * (b - a) * m), 1.0))
    h = 1.0 / (n - 1)
    f = np.clip((x - 1.0 + h) / h, 0.0, 1.0)
    return np.where(f > 0.0, 1.0 - h + h * (f + f * f - f ** 3), x)


def locked_nodes(R, dims, targets_pts, eps=1e-9):
    """Lattice points that stay: on a boundary face, next to where a target crosses that face (a target with CVs
    inside the lattice and beyond the face)."""
    n = np.array(dims)
    lock = np.zeros(int(np.prod(n)), dtype=bool)
    G = lock.reshape(dims[2], dims[1], dims[0])
    for X in targets_pts:
        s = coords(R, dims, X)
        inside = np.all((s >= -eps) & (s <= n - 1 + eps), axis=1)
        if not inside.any() or inside.all():
            continue
        for a in range(3):
            o = [b for b in range(3) if b != a]
            for side, beyond in ((0, s[:, a] < -eps), (dims[a] - 1, s[:, a] > n[a] - 1 + eps)):
                for p in s[beyond]:
                    q = [p[o[0]], p[o[1]]]
                    if not all(-1.0 <= q[m] <= n[o[m]] for m in range(2)):
                        continue
                    lo_ = [int(np.clip(np.floor(q[m]), 0, n[o[m]] - 1)) for m in range(2)]
                    hi_ = [int(np.clip(np.ceil(q[m]), 0, n[o[m]] - 1)) for m in range(2)]
                    for i0 in range(lo_[0], hi_[0] + 1):
                        for i1 in range(lo_[1], hi_[1] + 1):
                            ijk = [0, 0, 0]
                            ijk[a], ijk[o[0]], ijk[o[1]] = side, i0, i1
                            G[ijk[2], ijk[1], ijk[0]] = True
    return lock


def spline_weights(x, n):
    """Values and derivatives (m x n) at x (0 .. 1) of the n B-spline basis functions of a lattice direction: linear for
    2 points, quadratic with clamped uniform knots for more."""
    d = min(2, n - 1)
    k = np.concatenate([np.zeros(d), np.linspace(0.0, 1.0, n - d + 1), np.ones(d)])
    c = np.clip(np.searchsorted(k, x, side="right") - 1, d, n - 1)
    r = np.arange(len(x))
    W, G = np.zeros((len(x), n)), np.zeros((len(x), n))
    h = k[c + 1] - k[c]
    f = (x - k[c]) / h
    if d == 1:
        W[r, c - 1], W[r, c], G[r, c - 1], G[r, c] = 1 - f, f, -1 / h, 1 / h
        return W, G
    a0, a1 = k[c + 1] - k[c - 1], k[c + 2] - k[c]             # the linear functions' supports next to the span
    W[r, c - 2] = (1 - f) * (k[c + 1] - x) / a0
    W[r, c] = f * (x - k[c]) / a1
    W[r, c - 1] = 1 - W[r, c - 2] - W[r, c]
    G[r, c - 2], G[r, c] = -2 * (1 - f) / a0, 2 * f / a1
    G[r, c - 1] = -G[r, c - 2] - G[r, c]
    return W, G


def spline_points(L, dims, s, jac=False):
    """The points (and Jacobians) of the B-spline volume with the lattice points L at the parameters s (0 .. 1)."""
    (A, a), (B, b), (C, c) = [spline_weights(s[:, q], dims[q]) for q in range(3)]
    G = np.asarray(L, dtype=float).reshape(dims[2], dims[1], dims[0], 3)
    f = lambda x, y, z: np.einsum("pi,pj,pk,kjic->pc", x, y, z, G, optimize=True)
    return (f(A, B, C), np.stack([f(a, B, C), f(A, b, C), f(A, B, c)], 2)) if jac else f(A, B, C)


def spline_coords(R, dims, X, s, iters=60):
    """The parameters (0 .. 1) of the points X in the rest lattice's B-spline volume, from the start s."""
    s = np.clip(s, 0.0, 1.0)
    for _ in range(iters):
        P, J = spline_points(R, dims, s, True)
        try:
            ds = np.linalg.solve(J, (X - P)[:, :, None])[:, :, 0]
        except np.linalg.LinAlgError:
            ds = np.einsum("mij,mj->mi", np.linalg.pinv(J), X - P)
        new = np.clip(s + np.clip(ds, -0.25, 0.25), 0.0, 1.0)
        if float(np.abs(new - s).max(initial=0.0)) < 1e-13:
            break
        s = new
    return s


def deform(R, Pnow, dims, X, locked=None, eps=1e-9):
    """The points X moved by the lattice going from R (rest) to Pnow; points outside the rest lattice stay."""
    D = np.array(Pnow, dtype=float) - np.array(R, dtype=float)
    lock = np.zeros(len(D), bool) if locked is None else np.asarray(locked, dtype=bool)
    D[lock] = 0.0
    if len(X) == 0:
        return np.array(X, dtype=float)
    s = coords(np.array(R, dtype=float), dims, np.array(X, dtype=float))
    n = np.array(dims)
    inside = np.all((s >= -eps) & (s <= n - 1 + eps), axis=1)
    out = np.array(X, dtype=float).copy()
    if not inside.any():
        return out
    q = spline_coords(R, dims, out[inside], np.clip(s[inside], 0, n - 1) / (n - 1))
    for a, (first, last) in enumerate(locked_ends(lock, dims)):
        if last:
            q[:, a] = end_ease(q[:, a], dims[a])
        if first:
            q[:, a] = 1.0 - end_ease(1.0 - q[:, a], dims[a])
    out[inside] += spline_points(D, dims, q)
    return out


def locked_ends(lock, dims):
    """Per direction: (first face locked, last face locked). A face counts where most of its points are locked, so that the
    neighbours of a locked face do not."""
    G = np.asarray(lock, dtype=bool).reshape(dims[2], dims[1], dims[0])
    return [tuple(bool(np.take(G, i, axis=2 - a).mean() > 0.5) for i in (0, -1)) for a in range(3)]


# --------------------------------------------------------------------------- updating the targets

def _tuple_of(t):
    """("S", world surface) or ("C", world curve) of a target."""
    from . import is_surface
    from .curveedit import world
    from .surfedit import sworld
    return ("S", list(sworld(t))) if is_surface(t) else ("C", list(world(t)))


def _as_tuple(kind, T):
    """A stored (JSON) target tuple as the bridge takes it: points as tuples."""
    T = list(T)
    i = 6 if kind == "S" else 2
    T[i] = [tuple(map(float, p)) for p in T[i]]
    return tuple(T)


def _write_tuple(t, kind, T, P=None):
    from .curveedit import replace_curve
    from .surfedit import replace_surface
    if kind == "S":
        pts = T[6] if P is None else [tuple(map(float, p)) for p in P]
        replace_surface(t, (T[0], T[1], list(T[2]), list(T[3]), T[4], T[5], [tuple(p) for p in pts], T[7]))
    else:
        pts = T[2] if P is None else [tuple(map(float, p)) for p in P]
        replace_curve(t, (T[0], list(T[1]), [tuple(p) for p in pts], T[3]))


def apply(ob):
    """Engaged: refit the targets after the lattice. The number of targets changed."""
    import sys
    from .conformrig import mapped_curve, mapped_surface
    sc = sys.modules[__package__].sc
    d = data(ob)
    if not d.get("engaged"):
        return 0
    P = points(ob)
    R = np.array(d["rest"], dtype=float)
    if P.shape != R.shape:
        return 0
    n = 0
    fn = lambda X: deform(R, P, d["dims"], X, d.get("locked"))
    for name, (kind, T) in d["start"].items():
        t = bpy.data.objects.get(name)
        if t is None:
            continue
        T = _as_tuple(kind, T)
        C = mapped_surface(sc, T, fn) if kind == "S" else mapped_curve(sc, T, fn)
        _write_tuple(t, kind, T, C)
        n += 1
    return n


def auto_update(scene=None):
    return bool(getattr(scene or bpy.context.scene, "surfcore_lattice_auto_update", True))


_waiting = set()              # Auto Update off: lattices changed since the last Go


def on_lattice_changed(names):
    """Called from the depsgraph handler with the names of changed plain meshes."""
    for name in names:
        ob = bpy.data.objects.get(name)
        if is_lattice(ob) and not auto_update():
            _waiting.add(name)
        elif is_lattice(ob):
            try:
                apply(ob)
            except Exception as e:
                print(f"surfcore: lattice rig update failed: {e!r}")


# --------------------------------------------------------------------------- drawing (locked points, engaged)

_draw = {"handler": None}
_cut = {}                     # lattice name: (its points, the targets' points, the points a target would lock)


def crossing(ob, d, P):
    """Disengaged: the lattice points that engaging would lock (Alias shows them red at once)."""
    X = []
    for n in d["targets"]:
        t = bpy.data.objects.get(n)
        if t is not None:
            kind, T = _tuple_of(t)
            X.append(np.array(T[6] if kind == "S" else T[2], dtype=float))
    key = (P.tobytes(), b"".join(x.tobytes() for x in X))
    if ob.name not in _cut or _cut[ob.name][0] != key:
        _cut[ob.name] = (key, locked_nodes(P, d["dims"], X) if len(P) == int(np.prod(d["dims"])) else [])
    return _cut[ob.name][1]


def hide_locked(ob, locked):
    """Alias: the locked points cannot be picked. Hidden in the mesh (the overlay still draws them, red)."""
    flags = np.zeros(len(ob.data.vertices), bool) if locked is None else np.asarray(locked, dtype=bool)
    if ob.mode == 'EDIT':
        import bmesh
        bm = bmesh.from_edit_mesh(ob.data)
        for v, f in zip(bm.verts, flags):
            if f:
                v.select_set(False)
            v.hide_set(bool(f))
        for e in bm.edges:
            e.hide_set(any(v.hide for v in e.verts))
        bmesh.update_edit_mesh(ob.data)
        return
    me = ob.data
    me.vertices.foreach_set("hide", flags)
    ev = np.empty(2 * len(me.edges), np.int64)
    me.edges.foreach_get("vertices", ev)
    me.edges.foreach_set("hide", flags[ev.reshape(-1, 2)].any(axis=1))
    me.update()


def _draw_view():
    try:
        obs = [o for o in drawn_in_scene(bpy.context.scene, KEY) if is_lattice(o) and o.visible_get()]
    except (AttributeError, ReferenceError):
        return
    if not obs:
        return
    gpu.state.depth_test_set('NONE')
    gpu.state.blend_set('ALPHA')
    for ob in obs:
        d = _data_cached(ob)
        P = points(ob)
        lk = (d.get("locked") or []) if d.get("engaged") else crossing(ob, d, P)
        edges = grid_edges(d["dims"])
        red = [e for e in edges if max(e) < len(lk) and lk[e[0]] and lk[e[1]]]
        sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
        vp = gpu.state.viewport_get()
        sh.uniform_float("viewportSize", (vp[2], vp[3]))
        sh.uniform_float("lineWidth", 2.0)
        # Alias: solid lines when engaged (disengaged: Blender's wire), the locked ones red
        for es, colour in ((set(edges) - set(red) if d.get("engaged") else (), LINE_RGBA), (red, LOCK_RGBA)):
            pos = [tuple(map(float, P[i])) for e in es for i in e if max(e) < len(P)]
            if pos:
                sh.uniform_float("color", colour)
                batch_for_shader(sh, 'LINES', {"pos": pos}).draw(sh)
        pts = [tuple(map(float, P[i])) for i, f in enumerate(lk) if f and i < len(P)]
        for dots, rgba in ((pts, LOCK_RGBA), ([tuple(ob.matrix_world.translation)], PIVOT_RGBA)):
            if dots:
                sh = gpu.shader.from_builtin('POINT_UNIFORM_COLOR')
                gpu.state.point_size_set(9.0)
                sh.uniform_float("color", rgba)
                batch_for_shader(sh, 'POINTS', {"pos": dots}).draw(sh)
                gpu.state.point_size_set(1.0)
    if show_original(bpy.context.scene):
        sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
        vp = gpu.state.viewport_get()
        sh.uniform_float("viewportSize", (vp[2], vp[3]))
        sh.uniform_float("lineWidth", 1.0)
        sh.uniform_float("color", ORIG_RGBA)
        for ob in obs:
            for line in original_lines(ob):
                pos = [tuple(map(float, p)) for p in line]
                batch_for_shader(sh, 'LINES', {"pos": [q for a, b in zip(pos, pos[1:]) for q in (a, b)]}).draw(sh)
    gpu.state.blend_set('NONE')


_orig_lines = {}              # lattice name: (its stored text, polylines of the original targets)


def original_lines(ob, n=33, iso=5):
    """The targets as they were before the rig: curves, and `iso` isoparms each way of the surfaces (polylines)."""
    raw = ob[KEY]
    hit = _orig_lines.get(ob.name)
    if hit is not None and hit[0] == raw:
        return hit[1]
    out = polylines(data(ob)["orig"].values(), n, iso)
    _orig_lines[ob.name] = (raw, out)
    return out


def polylines(shapes, n=33, iso=5):
    """Polylines of stored (kind, tuple) shapes: curves, and `iso` isoparms each way of the surfaces."""
    import sys
    sc = sys.modules[__package__].sc
    out = []
    for kind, T in shapes:
        T = _as_tuple(kind, T)
        if kind == "C":
            a, b = T[1][T[0]], T[1][-T[0] - 1]
            out.append([sc.curve_eval(T, float(t), 0)[0] for t in np.linspace(a, b, 4 * n)])
            continue
        (u0, u1), (v0, v1) = (T[2][T[0]], T[2][-T[0] - 1]), (T[3][T[1]], T[3][-T[1] - 1])
        for f in np.linspace(0.0, 1.0, iso):
            u, v = u0 + (u1 - u0) * f, v0 + (v1 - v0) * f
            out.append(sc.surface_eval(T, [(float(u), float(x)) for x in np.linspace(v0, v1, n)])[0])
            out.append(sc.surface_eval(T, [(float(x), float(v)) for x in np.linspace(u0, u1, n)])[0])
    return out


def show_original(scene):
    """Show Original Geometry or Show All Geometry is on."""
    return bool(getattr(scene, "surfcore_lattice_show_original", False) or getattr(scene, "surfcore_lattice_show_all", False))


def hide_changed(scene):
    """Show Original Geometry (without Show All): the changed targets hidden while the originals are drawn; else shown again."""
    from . import display_child
    hide = bool(getattr(scene, "surfcore_lattice_show_original", False)) and not getattr(scene, "surfcore_lattice_show_all", False)
    for ob in [o for o in scene.objects if is_lattice(o)]:
        for n in data(ob)["targets"]:
            t = bpy.data.objects.get(n)
            for o in (t, display_child(t) if t is not None else None):
                if o is not None and o.name in bpy.context.view_layer.objects:
                    o.hide_set(hide)


def _settings_changed(scene, context):
    hide_changed(scene)
    _redraw(context)


def _redraw(context):
    for area in context.window.screen.areas if context.window else ():
        if area.type == 'VIEW_3D':
            area.tag_redraw()


# --------------------------------------------------------------------------- the toolbox

def make_lattice(context, targets, name="Lattice Rig", min_degree=(3, 3), min_spans=(4, 4)):
    from .rigs import _world_points, bbox
    lo, hi = bbox(targets)
    size = hi - lo
    thin = size < 1e-4 * size.max()                      # Alias: the lattice of a flat strip is as high as the strip is wide
    if thin.any() and not thin.all():
        half = 0.5 * float(size[~thin].min()) * thin
        lo, hi = lo - half, hi + half
    pad = PAD * float(size.max()) or 1e-3
    lo, hi = lo - pad, hi + pad
    dims = [2, 2, 2]
    me = bpy.data.meshes.new(name)
    ob = bpy.data.objects.new(name, me)
    context.scene.collection.objects.link(ob) if context.collection is None else context.collection.objects.link(ob)
    set_mesh(ob, box_points(lo, hi, dims), dims, (lo + hi) / 2)
    ob.display_type = 'WIRE'
    ob.show_in_front = True
    orig = {t.name: _tuple_of(t) for t in targets}
    _save(ob, {"targets": [t.name for t in targets], "dims": dims, "engaged": False,
               "orig": orig, "start": None, "rest": None, "locked": None, "min_degree": list(min_degree),
               "min_spans": list(min_spans)})
    return ob


class _Pick:
    def _lattice(self, context):
        ob = current(context)
        if ob is None:
            self.report({'INFO'}, f"{self.bl_label}: make a lattice first (Lattice Rig)")
        return ob


class SURFCORE_OT_lattice_rig(bpy.types.Operator):
    """Lattice Rig (Alias: Object Edit): a lattice box around the picked surfaces and curves; shape it while
    disengaged (Edit Mode, Split Lattice Edge), then Toggle Lattice Engage State and move its points: the targets
    inside follow"""
    bl_idname = "surfcore.lattice_rig"
    bl_label = "Lattice Rig"
    bl_options = {'REGISTER', 'UNDO'}
    min_degree_u: IntProperty(name="Minimum Degree U", default=3, min=1, max=9,
                              description="Alias' NURBS Control: when engaged, targets of lower degree are raised to "
                                          "it (exact) so they can follow the lattice (Alias' default is not known)")
    min_degree_v: IntProperty(name="Minimum Degree V", default=3, min=1, max=9)
    min_spans_u: IntProperty(name="Minimum Spans U", default=1, min=1, max=64,
                             description="Alias' NURBS Control: when engaged, every span of the targets is split evenly "
                                         "into the fewest equal parts giving at least this many (Alias 2027.1 keeps a "
                                         "2 x 1-span strip when engaged: 1)")
    min_spans_v: IntProperty(name="Minimum Spans V", default=1, min=1, max=64)

    def draw(self, context):
        lay = self.layout
        for p in ("min_degree_u", "min_degree_v", "min_spans_u", "min_spans_v"):
            lay.prop(self, p)
        draw_options(lay, context)

    def execute(self, context):
        from .prompts import _picked_inputs
        from .rigs import _targets
        obs = _targets(_picked_inputs(context))
        if not obs:
            self.report({'INFO'}, "Lattice Rig: pick the surfaces and curves to deform")
            return {'CANCELLED'}
        ob = make_lattice(context, obs, min_degree=(self.min_degree_u, self.min_degree_v),
                          min_spans=(self.min_spans_u, self.min_spans_v))
        for o in context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        context.view_layer.objects.active = ob
        from . import remember_selection
        remember_selection(context.view_layer)
        self.report({'INFO'}, f"Lattice Rig: {len(obs)} target(s), lattice disengaged: shape it (Edit Mode, Split "
                              "Lattice Edge), then Toggle Lattice Engage State")
        return {'FINISHED'}


class SURFCORE_OT_lattice_engage(_Pick, bpy.types.Operator):
    """Toggle Lattice Engage State (Alias): engaged, moving lattice points deforms the targets inside; disengaged, the
    lattice can be reshaped and split without changing them"""
    bl_idname = "surfcore.lattice_engage"
    bl_label = "Toggle Lattice Engage State"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        import sys
        from .conformrig import refine_curve, refine_surface
        sc = sys.modules[__package__].sc
        ob = self._lattice(context)
        if ob is None:
            return {'CANCELLED'}
        d = data(ob)
        if d.get("engaged"):
            d.update(engaged=False, rest=None, locked=None)
            hide_locked(ob, None)
            state = "disengaged: reshape or split it; the targets keep their shape"
        else:
            R = points(ob)
            start = {}
            md, ms = d.get("min_degree", [1, 1]), d.get("min_spans", [1, 1])
            for n in d["targets"]:
                t = bpy.data.objects.get(n)
                if t is None:
                    continue
                kind, T = _tuple_of(t)                  # raised and split: the shape stays, it can follow better
                T = list(refine_surface(sc, tuple(T), md, ms) if kind == "S" else refine_curve(sc, tuple(T), md[0], ms[0]))
                _write_tuple(t, kind, T)
                start[n] = (kind, [list(x) if isinstance(x, (list, tuple)) else x for x in T])
            pts_of = lambda kind, T: np.array(T[6] if kind == "S" else T[2], dtype=float)
            lk = locked_nodes(R, d["dims"], [pts_of(k_, T_) for k_, T_ in start.values()])
            d.update(engaged=True, rest=[list(map(float, p)) for p in R], start=start, locked=[bool(x) for x in lk])
            hide_locked(ob, lk)
            state = f"engaged: move its points ({int(lk.sum())} locked, red)"
        _save(ob, d)
        _redraw(context)
        self.report({'INFO'}, f"Lattice Rig {state}")
        return {'FINISHED'}


def draw_options(lay, context, title=False):
    """Alias' Control Options and Lattice Rig Options (scene settings); Go while Auto Update is off."""
    sc_ = context.scene
    if title:
        lay.label(text="Lattice Rig", icon='MOD_LATTICE')
    for p in SCENE_PROPS:
        lay.prop(sc_, p)
    if not auto_update(sc_):
        lay.operator("surfcore.lattice_go")


def draw_control(layout, context):
    """The Lattice Rig's options at the top of the Surfacing sidebar while a lattice is the active object (Alias keeps the tool's
    control box open while the rig runs). True when drawn."""
    if not is_lattice(context.view_layer.objects.active):
        return False
    draw_options(layout.box(), context, title=True)
    return True


class SURFCORE_OT_lattice_go(_Pick, bpy.types.Operator):
    """Go (Alias' Lattice Rig with Auto Update off): update the targets after the lattice's changes"""
    bl_idname = "surfcore.lattice_go"
    bl_label = "Go"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        ob = self._lattice(context)
        if ob is None:
            return {'CANCELLED'}
        if ob.mode == 'EDIT':
            ob.update_from_editmode()
        n = apply(ob)
        _waiting.discard(ob.name)
        self.report({'INFO'}, f"Lattice Rig: {n} target(s) updated" if data(ob).get("engaged") else "Lattice Rig: disengaged, nothing to update")
        return {'FINISHED'}


def mesh_output(context, ob, names=None):
    """Mesh Output (Alias: "NURBS are tessellated and output as mesh surfaces"): each surface target replaced by a mesh of the same
    name, tessellated as NURBS to Mesh does with its defaults (tolerance 1 mm, edges up to 50 mm). Curves stay. The meshes' names.
    names: the targets (None: the lattice's)."""
    from types import SimpleNamespace
    from . import display_child, is_surface
    from .meshtools import SURFCORE_OT_nurbs_to_mesh
    per_m = 1.0 / (context.scene.unit_settings.scale_length or 1.0)
    opts = SimpleNamespace(use_existing=False, tessellator="ACCURATE", tolerance=0.001 * per_m, limit_edge=True, max_edge=0.05 * per_m,
                           merge_type="MODELING")
    out = []
    for n in data(ob)["targets"] if names is None else names:
        t = bpy.data.objects.get(n)
        if t is None or not is_surface(t):
            continue
        m = SURFCORE_OT_nurbs_to_mesh._mesh(opts, [t])
        if m is None:
            continue
        for o in [display_child(t), t]:
            if o is not None:
                me = o.data if o.type == 'MESH' else None
                bpy.data.objects.remove(o)
                if me is not None and me.users == 0:
                    bpy.data.meshes.remove(me)
        m.name = m.data.name = n
        out.append(m.name)
    return out


def _axis_index(direction):
    return "UVW".index(direction)


def split(ob, axis, at):
    """Insert a belt across direction axis at at (0 .. 1 of the lattice along it); its points interpolated."""
    d = data(ob)
    dims = list(d["dims"])
    P = points(ob).reshape(dims[2], dims[1], dims[0], 3)
    G = np.moveaxis(P, 2 - axis, 0)              # the split direction first
    n = dims[axis]
    x = float(np.clip(at, 0.0, 1.0)) * (n - 1)
    c = int(np.clip(np.floor(x), 0, n - 2))
    f = x - c
    if f < 1e-6 or f > 1 - 1e-6:
        raise ValueError("a belt is there already")
    new = G[c] * (1 - f) + G[c + 1] * f
    G = np.concatenate([G[:c + 1], new[None], G[c + 1:]], axis=0)
    dims[axis] += 1
    P = np.moveaxis(G, 0, 2 - axis).reshape(-1, 3)
    set_mesh(ob, P, dims)
    d["dims"] = dims
    _save(ob, d)
    return dims


def delete_belt(ob, axis, at):
    """Remove the inner belt across direction axis nearest to at (0 .. 1)."""
    d = data(ob)
    dims = list(d["dims"])
    n = dims[axis]
    if n <= 2:
        raise ValueError("no belt in that direction")
    P = points(ob).reshape(dims[2], dims[1], dims[0], 3)
    G = np.moveaxis(P, 2 - axis, 0)
    i = int(np.clip(round(float(at) * (n - 1)), 1, n - 2))
    G = np.delete(G, i, axis=0)
    dims[axis] -= 1
    set_mesh(ob, np.moveaxis(G, 0, 2 - axis).reshape(-1, 3), dims)
    d["dims"] = dims
    _save(ob, d)
    return dims


def _edge_from_edit(ob, d):
    """(direction, its 0 .. 1 range of the picked edge) when two neighbouring lattice points are selected in Edit
    Mode, else None."""
    if ob.mode != 'EDIT':
        return None
    import bmesh
    bm = bmesh.from_edit_mesh(ob.data)
    sel = [v.index for v in bm.verts if v.select]
    if len(sel) != 2:
        return None
    nx, ny, nz = d["dims"]
    ijk = [(i % nx, (i // nx) % ny, i // (nx * ny)) for i in sel]
    diff = [abs(a - b) for a, b in zip(*ijk)]
    if sorted(diff) != [0, 0, 1]:
        return None
    a = diff.index(1)
    lo = min(ijk[0][a], ijk[1][a])
    return a, lo / (d["dims"][a] - 1), (lo + 1) / (d["dims"][a] - 1)


class SURFCORE_OT_lattice_split(_Pick, bpy.types.Operator):
    """Split Lattice Edge (Alias): a belt of new lattice points around the lattice, across a lattice edge (in Edit
    Mode: the two picked neighbouring points' edge); only while disengaged"""
    bl_idname = "surfcore.lattice_split"
    bl_label = "Split Lattice Edge"
    bl_options = {'REGISTER', 'UNDO'}
    direction: EnumProperty(name="Direction", items=DIRS, default="U",
                            description="The lattice direction split (Object Mode; in Edit Mode the picked edge's)")
    position: FloatProperty(name="Position", default=0.5, min=0.0, max=1.0, subtype='FACTOR',
                            description="Where the belt goes: along the picked edge (Edit Mode; Alias: Ctrl splits "
                                        "midway, 0.5) or along the whole lattice (Object Mode)")

    def execute(self, context):
        ob = self._lattice(context)
        if ob is None:
            return {'CANCELLED'}
        d = data(ob)
        if d.get("engaged"):
            self.report({'INFO'}, "Split Lattice Edge: only while the lattice is disengaged (Alias)")
            return {'CANCELLED'}
        e = _edge_from_edit(ob, d)
        if e is not None:
            a, t0, t1 = e
            at = t0 + (t1 - t0) * self.position
        else:
            a, at = _axis_index(self.direction), self.position
        mode = ob.mode
        try:
            dims = split(ob, a, at)
        except ValueError as err:
            self.report({'INFO'}, f"Split Lattice Edge: {err}")
            return {'CANCELLED'}
        if mode == 'EDIT':
            _edit_mode()
        self.report({'INFO'}, f"Split Lattice Edge: lattice {dims[0]} x {dims[1]} x {dims[2]} points")
        return {'FINISHED'}


class SURFCORE_OT_lattice_delete_edge(_Pick, bpy.types.Operator):
    """Delete Lattice Edge (Alias): removes a belt added by Split Lattice Edge (in Edit Mode: the belt through the
    picked point); only while disengaged"""
    bl_idname = "surfcore.lattice_delete_edge"
    bl_label = "Delete Lattice Edge"
    bl_options = {'REGISTER', 'UNDO'}
    direction: EnumProperty(name="Direction", items=DIRS, default="U")
    position: FloatProperty(name="Position", default=0.5, min=0.0, max=1.0, subtype='FACTOR',
                            description="The belt nearest this place along the lattice (Object Mode)")

    def execute(self, context):
        ob = self._lattice(context)
        if ob is None:
            return {'CANCELLED'}
        d = data(ob)
        if d.get("engaged"):
            self.report({'INFO'}, "Delete Lattice Edge: only while the lattice is disengaged")
            return {'CANCELLED'}
        a, at = _axis_index(self.direction), self.position
        mode = ob.mode
        if mode == 'EDIT':                       # the belt through the picked point, in the chosen direction
            import bmesh
            bm = bmesh.from_edit_mesh(ob.data)
            sel = [v.index for v in bm.verts if v.select]
            if len(sel) >= 1:
                nx, ny, _nz = d["dims"]
                ijk = [(i % nx, (i // nx) % ny, i // (nx * ny)) for i in sel]
                # the belts all the picked points lie in: one for an edge of a belt (Alias), up to three for a point
                on = [q for q in range(3) if len({t[q] for t in ijk}) == 1 and 0 < ijk[0][q] < d["dims"][q] - 1]
                if not on:
                    self.report({'INFO'}, "Delete Lattice Edge: pick an edge or a point of a belt added by Split Lattice Edge "
                                          "(not an outer edge, nor one along the split direction)")
                    return {'CANCELLED'}
                a = a if a in on else on[0]
                self.direction = DIRS[a][0]
                at = ijk[0][a] / (d["dims"][a] - 1)
        try:
            dims = delete_belt(ob, a, at)
        except ValueError as err:
            self.report({'INFO'}, f"Delete Lattice Edge: {err}")
            return {'CANCELLED'}
        if mode == 'EDIT':
            _edit_mode()
        self.report({'INFO'}, f"Delete Lattice Edge: lattice {dims[0]} x {dims[1]} x {dims[2]} points")
        return {'FINISHED'}


class SURFCORE_OT_lattice_center_pivot(_Pick, bpy.types.Operator):
    """Center Lattice Pivot (Alias): the pivot, the point about which the lattice points are scaled, goes to the middle of the picked
    lattice points; with none picked to the middle of the lattice"""
    bl_idname = "surfcore.lattice_center_pivot"
    bl_label = "Center Lattice Pivot"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        ob = self._lattice(context)
        if ob is None:
            return {'CANCELLED'}
        P, sel = points(ob), picked_points(ob)
        set_pivot(ob, middle(P[sel] if sel else P))
        _redraw(context)
        self.report({'INFO'}, f"Center Lattice Pivot: the middle of {f'{len(sel)} picked point(s)' if sel else 'the lattice'}")
        return {'FINISHED'}


class SURFCORE_OT_lattice_clear(_Pick, bpy.types.Operator):
    """Lattice Clear Selection (Alias): clears the selection of the lattice points"""
    bl_idname = "surfcore.lattice_clear"
    bl_label = "Lattice Clear Selection"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        ob = self._lattice(context)
        if ob is None:
            return {'CANCELLED'}
        n = len(picked_points(ob))
        if ob.mode == 'EDIT':
            import bmesh
            bm = bmesh.from_edit_mesh(ob.data)
            for q in (*bm.verts, *bm.edges):
                q.select_set(False)
            bm.select_history.clear()
            bmesh.update_edit_mesh(ob.data)
        self.report({'INFO'}, f"Lattice Clear Selection: {n} point(s) unpicked")
        return {'FINISHED'}


def _ask_again(op, context):
    """Alias: after Revert and Commit nothing is picked and the tool asks for new targets (only when started from the UI)."""
    if not op.options.is_invoke:
        return
    from . import remember_selection
    for o in context.selected_objects:
        o.select_set(False)
    remember_selection(context.view_layer)
    bpy.app.timers.register(_start_rig, first_interval=0.05)


def _start_rig():
    from .history import _view_override
    over = _view_override(bpy.context)
    if over is not None and not bpy.context.selected_objects:
        with over:
            bpy.ops.surfcore.lattice_rig('INVOKE_DEFAULT')
    return None


def _edit_mode():
    """Back into Edit Mode with the selection sync held (it would pull display meshes into Edit Mode too)."""
    import sys
    pkg = sys.modules[__package__]
    pkg._busy = True
    try:
        bpy.ops.object.mode_set(mode='EDIT')
    finally:
        pkg._busy = False


def _end(context, ob):
    _waiting.discard(ob.name)
    _orig_lines.pop(ob.name, None)
    if ob.mode == 'EDIT':
        bpy.ops.object.mode_set(mode='OBJECT')
    me = ob.data
    bpy.data.objects.remove(ob)
    if me.users == 0:
        bpy.data.meshes.remove(me)
    _redraw(context)


def _show_all_again(context, ob):
    """The rig ends: targets hidden by Show Original Geometry are shown again."""
    from . import display_child
    for n in data(ob)["targets"]:
        t = bpy.data.objects.get(n)
        for o in (t, display_child(t) if t is not None else None):
            if o is not None and o.name in context.view_layer.objects and o.hide_get():
                o.hide_set(False)


class SURFCORE_OT_lattice_revert(_Pick, bpy.types.Operator):
    """Revert (Alias' Lattice Rig): the targets as they were before the Lattice Rig; the lattice is deleted"""
    bl_idname = "surfcore.lattice_revert"
    bl_label = "Revert Lattice Rig"
    description = classmethod(tip)
    bl_options = {'REGISTER', 'UNDO'}

    def invoke(self, context, event):
        # (Alias asks first)
        return context.window_manager.invoke_confirm(self, event, title="Confirm", confirm_text="Yes", message="REVERT will remove all Lattice Rig output geometry and delete the current Lattice Rig. Do you want to continue?")

    def execute(self, context):
        ob = self._lattice(context)
        if ob is None:
            return {'CANCELLED'}
        d = data(ob)
        _show_all_again(context, ob)
        _end(context, ob)
        for n, (kind, T) in d["orig"].items():
            t = bpy.data.objects.get(n)
            if t is not None:
                _write_tuple(t, kind, T)
        _ask_again(self, context)
        self.report({'INFO'}, f"Lattice Rig reverted: {len(d['orig'])} target(s) restored")
        return {'FINISHED'}


class SURFCORE_OT_lattice_commit(_Pick, bpy.types.Operator):
    """Commit (Alias' Lattice Rig): keep the deformed targets and end the rig (the lattice is deleted)"""
    bl_idname = "surfcore.lattice_commit"
    bl_label = "Commit Lattice Rig"
    description = classmethod(tip)
    bl_options = {'REGISTER', 'UNDO'}

    def invoke(self, context, event):
        # (Alias asks first)
        return context.window_manager.invoke_confirm(self, event, title="Confirm", confirm_text="Yes", message="COMMIT will keep the changed targets, drop their original geometry and delete the current Lattice Rig. Do you want to continue?")

    def execute(self, context):
        ob = self._lattice(context)
        if ob is None:
            return {'CANCELLED'}
        if ob.mode == 'EDIT':
            ob.update_from_editmode()
        if ob.name in _waiting:                     # Auto Update off: the last changes still wait for Go
            apply(ob)
        n = len(data(ob)["targets"])
        _show_all_again(context, ob)
        meshes = mesh_output(context, ob) if getattr(context.scene, "surfcore_lattice_mesh_output", False) else []
        _end(context, ob)
        _ask_again(self, context)
        self.report({'INFO'}, f"Lattice Rig committed: {n} target(s)" + (f", {len(meshes)} as meshes" if meshes else ""))
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_lattice_rig, SURFCORE_OT_lattice_engage, SURFCORE_OT_lattice_split,
           SURFCORE_OT_lattice_delete_edge, SURFCORE_OT_lattice_center_pivot, SURFCORE_OT_lattice_clear, SURFCORE_OT_lattice_revert, SURFCORE_OT_lattice_commit,
           SURFCORE_OT_lattice_go)
SCENE_PROPS = ("surfcore_lattice_auto_update", "surfcore_lattice_mesh_output", "surfcore_lattice_show_original", "surfcore_lattice_show_all")


def _scene_props():
    from bpy.props import BoolProperty
    S = bpy.types.Scene
    S.surfcore_lattice_auto_update = BoolProperty(
        name="Auto Update", default=True,
        description="Any change of the lattice updates the targets at once (Alias' default); off: they wait for Go")
    S.surfcore_lattice_mesh_output = BoolProperty(name="Mesh Output", default=False,
                                                  description="Commit gives the target surfaces as meshes (tessellated)")
    S.surfcore_lattice_show_original = BoolProperty(name="Show Original Geometry", default=False, update=_settings_changed,
                                                    description="The geometry as it was before the Lattice Rig")
    S.surfcore_lattice_show_all = BoolProperty(name="Show All Geometry", default=False, update=_settings_changed,
                                               description="Both the original and the changed geometry")


def register():
    from .prompts import PICKS, prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c) if c.bl_idname in PICKS else c)
    _scene_props()
    if _draw["handler"] is None:
        _draw["handler"] = bpy.types.SpaceView3D.draw_handler_add(_draw_view, (), 'WINDOW', 'POST_VIEW')


def unregister():
    if _draw["handler"] is not None:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(_draw["handler"], 'WINDOW')
        except ValueError:
            pass
        _draw["handler"] = None
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
    for p in SCENE_PROPS:
        if hasattr(bpy.types.Scene, p):
            delattr(bpy.types.Scene, p)
