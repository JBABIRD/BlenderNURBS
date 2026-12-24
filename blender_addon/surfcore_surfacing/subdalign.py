# SPDX-License-Identifier: GPL-3.0-or-later
"""Subdiv Align Curve / Subdiv Align Surface (Alias Subdivision menu): the border of a subdivision mesh laid along NURBS.

Align > Surface (Surfcore's own way, for one model of subdivision and NURBS): the subdivision surface itself meets the curve
(position) or a surface's edge (G0 position, G1 tangent, G2 curvature): the rows of cage vertices at the border move
(subdseam.py). The border is where the subdivision display ends: a border of the mesh, or that of an area settled without Link.
G2 at a border of the mesh puts one row of faces beyond it, under the NURBS surface, which the display leaves out.
Align > CVs (Alias' way, from its help): the picked cage vertices themselves go onto the curve or the surface.

History: the mesh knows its alignments (key `sc_subd_align`: a list, one per run) and is solved again, all of them together,
when a curve, a surface or the cage itself changes (`follow`, `cage_changed`). Which edges and vertices belong to a run is
written in attributes of the mesh, so that loop cuts keep it. Two more hold where each vertex was before the alignments and
where they put it: what the user moves since starts from its new place, everything else from the old one, so that the cage
comes back with the NURBS and a second solve changes nothing.
"""
import json

import bmesh
import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, StringProperty

from . import subdseam
from .subdsurf import MARKS, ROW, _read, cages, finish, modifier_of

KEY = "sc_subd_align"
RUN, POINTS = "sc_align_run", "sc_align_points"         # attributes: the run an edge / a vertex belongs to
FROM, TO = "sc_align_from", "sc_align_to"               # where a vertex was before the alignments, where they put it
LEVEL = {"G0": 0, "G1": 1, "G2": 2}
OWN = "sc_own"


BY_POINT = ("CVS", "LIMIT")          # Align > Control Cage, Limit Surface: Alias' ways, the picked points only


def records(ob):
    try:
        v = json.loads(ob[KEY]) if ob is not None and KEY in ob else []
    except (TypeError, ValueError):
        return []
    return v if isinstance(v, list) else []


def _store(ob, recs):
    if recs:
        ob[KEY] = json.dumps(recs)
    elif KEY in ob:
        del ob[KEY]


# --------------------------------------------------------------------------- the mesh's attributes
def _get(me, name, domain, kind, n, width=1):
    a = me.attributes.get(name)
    out = np.zeros(n * width, dtype=np.float32 if width == 3 else np.int32)
    if a is None or a.domain != domain or a.data_type != kind or len(a.data) != n:
        return None
    a.data.foreach_get("vector" if width == 3 else "value", out)
    return out.reshape(-1, 3) if width == 3 else out


def _set(me, name, domain, kind, values):
    a = me.attributes.get(name)
    if a is not None and (a.domain != domain or a.data_type != kind):
        me.attributes.remove(a)
        a = None
    if a is None:
        a = me.attributes.new(name, kind, domain)
    v = np.asarray(values)
    a.data.foreach_set("vector" if v.ndim == 2 else "value", v.astype(np.float32 if v.ndim == 2 else np.int32).ravel())


def _drop_attributes(me, names):
    for n in names:
        a = me.attributes.get(n)
        if a is not None:
            me.attributes.remove(a)


def _co(me):
    out = np.empty(3 * len(me.vertices), dtype=np.float32)
    me.vertices.foreach_get("co", out)
    return out.reshape(-1, 3)


def _edges(me):
    out = np.empty(2 * len(me.edges), dtype=np.int64)
    me.edges.foreach_get("vertices", out)
    return out.reshape(-1, 2)


def _numbers(me, name, domain):
    n = len(me.edges) if domain == 'EDGE' else len(me.vertices) if domain == 'POINT' else len(me.polygons)
    v = _get(me, name, domain, 'INT', n)
    return np.zeros(n, dtype=np.int32) if v is None else v


# --------------------------------------------------------------------------- the cage
def _mirrors(ob, mods):
    """The reflections of the Mirror modifiers, in the object's own space: all their products, the identity first."""
    out = [np.eye(4)]
    for m in mods:
        if m.type != 'MIRROR':
            continue
        to = np.eye(4)
        if m.mirror_object is not None:
            to = np.array(m.mirror_object.matrix_world.inverted() @ ob.matrix_world)
        for i in range(3):
            if m.use_axis[i]:
                r = np.eye(4)
                r[i, i] = -1.0
                R = np.linalg.inv(to) @ r @ to
                out += [R @ x for x in out]
    return out


def read(ob):
    """The mesh as it is subdivided (subdsurf._read's dict, in world space), with "own" (subdseam.Cage: the mesh's own vertex of each
    vertex) and "mine": which faces are the mesh's own, not a Mirror's."""
    if ob.data.shape_keys is not None:
        raise ValueError(f"{ob.name} has shape keys: apply them first")
    sub = modifier_of(ob)
    names = [m.name for m in ob.modifiers]
    before = [m for m in ob.modifiers if m.show_viewport and m != sub and (sub is None or names.index(m.name) < names.index(sub.name))]
    before = [m for m in before if not (m.type == 'NODES' and m.node_group is not None and m.node_group.name.startswith("Surfcore "))]
    M = np.array(ob.matrix_world, dtype=np.float64)
    creased = sub is None or sub.use_creases
    if not before:
        c = _read(ob.data, M, creased)
        c["own"], c["mine"] = subdseam.Cage(len(c["V"])), np.ones(len(c["polys"]), bool)
    else:
        tmp = ob.copy()
        tmp.data = ob.data.copy()
        try:
            _set(tmp.data, OWN, 'POINT', 'INT', np.arange(len(tmp.data.vertices)))
            keep = {m.name for m in before}
            for m in list(tmp.modifiers):
                if m.name not in keep:
                    tmp.modifiers.remove(m)
            bpy.context.scene.collection.objects.link(tmp)
            ev = tmp.evaluated_get(bpy.context.evaluated_depsgraph_get())
            me = ev.to_mesh()
            src = _get(me, OWN, 'POINT', 'INT', len(me.vertices))
            c = _read(me, M, creased)
            ev.to_mesh_clear()
        finally:
            data = tmp.data
            bpy.data.objects.remove(tmp, do_unlink=True)
            bpy.data.meshes.remove(data)
        if src is None:
            raise ValueError(f"the modifiers before the subdivision of {ob.name} make a new mesh: apply them first")
        c["own"], c["mine"] = _origins(ob, before, c, src, M)
    c["smooth"] = sub is not None and sub.boundary_smooth == 'ALL'
    return c


def _origins(ob, mods, c, src, M):
    base = _co(ob.data).astype(float) @ M[:3, :3].T + M[:3, 3]
    inv = np.linalg.inv(M)
    R = [M @ r @ inv for r in _mirrors(ob, mods)]
    at = np.array([base[src] @ r[:3, :3].T + r[:3, 3] for r in R])              # [mirror, vertex, 3]
    d = np.linalg.norm(at - c["V"][None], axis=2)
    size = max(float(np.ptp(base, axis=0).max()), 1e-12)
    which = d.argmin(axis=0)
    near = max([m.merge_threshold for m in mods if m.type == 'MIRROR' and m.use_mirror_merge] or [0.0]) * float(np.abs(np.linalg.det(M[:3, :3]))) ** (1 / 3)
    if d.min(axis=0).max() > near + 1e-5 * size:
        raise ValueError(f"modifiers before the subdivision move the points of {ob.name} (only Mirror can stay): apply them first")
    L, t = np.zeros((len(src), 3, 3)), np.zeros((len(src), 3))
    first = np.zeros(len(src), bool)
    same = np.linalg.norm(at - at[which, np.arange(len(src))][None], axis=2) <= near + 1e-6 * size       # (on a plane: its own image)
    for v in range(len(src)):
        on = np.flatnonzero(same[:, v])
        L[v] = np.mean([R[i][:3, :3] for i in on], axis=0)
        t[v] = np.mean([R[i][:3, 3] for i in on], axis=0)
        first[v] = 0 in on
    return subdseam.Cage(len(src), src, L, t), np.array([bool(first[p].all()) for p in c["polys"]])


class Border:
    """Where the subdivision display ends: `seam` {(a, b): face} the edges in their faces' direction; out: those with nothing
    beyond (the rest border on faces that are left out); shown / hidden: the faces at each vertex. beside: the numbers of the settled
    areas that count as left out (None: all; an area settled later, from an aligned mesh, is still a part of it)."""

    def __init__(self, c, beside=None):
        self.c = c
        polys = c["polys"]
        hide = self.hide = c["marks"] > 0 if beside is None else c["strip"] | np.isin(c["marks"], sorted(beside))
        self.shown, self.hidden, sides, beyond = {}, {}, {}, set()
        for f, p in enumerate(polys):
            for i, a in enumerate(p):
                (self.hidden if hide[f] else self.shown).setdefault(a, []).append(f)
                b = p[(i + 1) % len(p)]
                if hide[f]:
                    beyond.add((min(a, b), max(a, b)))
                else:
                    sides.setdefault((min(a, b), max(a, b)), []).append((a, b, f))
        mine = c["mine"]
        one = [v[0] for v in sides.values() if len(v) == 1]
        self.edge_uses = {k: len(v) for k, v in sides.items()}
        self.seam = {(a, b): f for a, b, f in one if mine[f]}
        self.out = {(a, b) for a, b in self.seam if (min(a, b), max(a, b)) not in beyond}
        self.next, self.last = {}, {}
        for a, b in self.seam:
            self.next.setdefault(a, []).append(b)
            self.last.setdefault(b, []).append(a)

    def corner(self, v):
        """A border turns here: the vertex has one face, and the limit surface a corner."""
        return len(self.shown.get(v, ())) == 1

    def paths(self, edges):
        """These seam edges as chains [[(a, b), ...]], a closed one from its lowest vertex."""
        left, out = set(edges), []
        while left:
            e = min(left)
            chain = [e]
            left.discard(e)
            while True:
                n = [(chain[-1][1], b) for b in self.next.get(chain[-1][1], ()) if (chain[-1][1], b) in left]
                if len(n) != 1:
                    break
                chain.append(n[0])
                left.discard(n[0])
            while chain[0][0] != chain[-1][1]:
                n = [(a, chain[0][0]) for a in self.last.get(chain[0][0], ()) if (a, chain[0][0]) in left]
                if len(n) != 1:
                    break
                chain.insert(0, n[0])
                left.discard(n[0])
            out.append(chain)
        return out

    def sides(self):
        """All of the border in chains from corner to corner."""
        out = []
        for ch in self.paths(self.seam):
            cut = [i for i, (a, _b) in enumerate(ch) if self.corner(a)]
            if ch[0][0] == ch[-1][1]:
                if cut:
                    ch = ch[cut[0]:] + ch[:cut[0]]
                    cut = [i - cut[0] for i in cut]
            cut = sorted({0, *cut, len(ch)})
            out += [ch[i:j] for i, j in zip(cut, cut[1:])]
        return out

    def neighbours(self, v, faces):
        out = {}
        for f in faces:
            p = self.c["polys"][f]
            i = p.index(v)
            for q in (p[i - 1], p[(i + 1) % len(p)]):
                out.setdefault(q, []).append(f)
        return out

    def rows(self, run):
        """The vertices at a run of seam edges [(a, b)]: subdseam.references' rows. ends: where the run ends in the middle of the
        border, the vertex after it goes along (the limit surface at the run's last edge hangs on it)."""
        on = {v for e in run for v in e}
        first, beyond, ends = [], [], []
        ends += [(a, x) for a, _b in run for x in self.last.get(a, ()) if x not in on and not self.corner(a)]
        ends += [(b, x) for _a, b in run for x in self.next.get(b, ()) if x not in on and not self.corner(b)]
        run_, on = on, on | {x for _v, x in ends}
        for v in sorted(on):
            shown = self.neighbours(v, self.shown.get(v, ()))
            for q in shown:
                border = (v, q) in self.seam or (q, v) in self.seam
                if q not in on and (not border or v in run_ and self.corner(v)):
                    first.append((v, q))
            beyond += [(v, q) for q in self.neighbours(v, self.hidden.get(v, ())) if q not in on and q not in shown]
        return {"edges": run, "first": first, "beyond": beyond, "ends": ends}

    def made(self, row):
        """The rows of faces put beyond a border (row: the faces of them): [(their vertex, border vertex, the vertex opposite)]."""
        fs = np.flatnonzero(row).tolist()
        solid = {v for f, p in enumerate(self.c["polys"]) if not row[f] for v in p}
        at = {}
        for f in fs:
            for v in self.c["polys"][f]:
                at.setdefault(v, []).append(f)
        out, V = [], self.c["V"]
        for w in sorted(set(at) - solid):
            nb = self.neighbours(w, at[w])
            base = [v for v in nb if v in solid]
            mine = {v for f in at[w] for v in self.c["polys"][f]}
            if base:
                v = base[0]
                opp = [q for q in self.neighbours(v, self.shown.get(v, ())) if q not in mine]
            else:                                               # the corner between two rows
                v = min(nb)
                opp = [q for q in self.neighbours(v, at[v]) if q != w and q not in solid]
            if opp:
                d = V[w] - V[v]
                out.append((w, v, min(opp, key=lambda q: float((V[q] - V[v]) @ d) / max(float(np.linalg.norm(V[q] - V[v])), 1e-300))))
        return out


# --------------------------------------------------------------------------- the target
def _spans(k):
    return len(set(k)) - 1


def target(rec):
    """subdseam.Edge of a run's curve or surface edge, in world space."""
    from . import sc, surface_tuple, trimedge
    from .surftools import curve_world
    ob = bpy.data.objects.get(rec["target"])
    if ob is None:
        raise ValueError(f"{rec['target']} is missing")
    lo, hi = rec["start"], rec["end"]
    if hi - lo < 1e-3:
        raise ValueError("Start must lie before End")
    if rec["edge"] is None:
        C = curve_world(ob)
        a, b = C[1][C[0]], C[1][-C[0] - 1]
        t = np.linspace(a + (b - a) * lo, a + (b - a) * hi, min(1201, max(201, 24 * _spans(C[1]) + 1)))
        at = lambda s: np.array([sc.curve_eval(C, float(x), 0)[0] for x in np.interp(s, np.arange(len(t)), t)])
        return subdseam.Edge(at(np.arange(len(t))), t, exact=at)
    S, e = surface_tuple(ob, world=True), rec["edge"]
    (u0, u1), (v0, v1) = trimedge._domain(S)
    n = min(1201, max(201, 24 * max(_spans(S[2]), _spans(S[3])) + 1))
    if trimedge.is_trim(e):
        e, uv = trimedge.find(ob, e, S)
        uv = np.array(uv if not trimedge.is_trim(e) else trimedge._smooth(S, uv, 400)[0], float)
    else:
        uv = np.array({"U0": [(u0, v0), (u0, v1)], "U1": [(u1, v0), (u1, v1)], "V0": [(u0, v0), (u1, v0)], "V1": [(u0, v1), (u1, v1)]}[e], float)
    z = np.array([u1 - u0, v1 - v0])
    d = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(uv / z, axis=0), axis=1))])
    if d[-1] <= 0.0:
        raise ValueError(f"the edge of {ob.name} has no length")
    t = np.linspace(d[-1] * lo, d[-1] * hi, n)
    U = np.stack([np.interp(t, d, uv[:, 0]), np.interp(t, d, uv[:, 1])], axis=1)
    rows = np.arange(n)
    exact = lambda s: np.array(sc.surface_eval(S, list(zip(np.interp(s, rows, U[:, 0]).tolist(), np.interp(s, rows, U[:, 1]).tolist())))[0])
    if rec["edge"] in ("U0", "U1", "V0", "V1"):
        way = {"U0": (1.0, 0.0), "U1": (-1.0, 0.0), "V0": (0.0, 1.0), "V1": (0.0, -1.0)}[rec["edge"]]
        into = np.tile(way, (n, 1))
    else:
        loops = trimedge.loops_of(ob) or [[(u0, v0), (u1, v0), (u1, v1), (u0, v1)]]
        g = np.gradient(U / z, axis=0)
        into = trimedge._kept_side(S, loops, [tuple(q) for q in U], n // 2) * np.stack([-g[:, 1], g[:, 0]], axis=1)
    N, O, H = np.zeros((n, 3)), np.zeros((n, 3)), np.zeros((n, 3, 3))
    P = exact(rows)
    for i, (u, v) in enumerate(U):
        D = sc.surface_derivs(S, float(u), float(v), 2)
        a, b = np.array(D[1][0]), np.array(D[0][1])
        m = np.cross(a, b)
        size = np.linalg.norm(m)
        if size <= 1e-12 * max(a @ a, b @ b, 1e-300):           # a pole at the edge's end: as beside it
            N[i] = np.nan
            continue
        N[i] = m / size
        B = np.linalg.pinv(np.stack([a, b], axis=1))
        q = np.array([[N[i] @ np.array(D[2][0]), N[i] @ np.array(D[1][1])], [N[i] @ np.array(D[1][1]), N[i] @ np.array(D[0][2])]])
        H[i] = B.T @ q @ B
        O[i] = -(a * z[0] * into[i, 0] + b * z[1] * into[i, 1])
    bad = np.isnan(N[:, 0])
    if bad.all():
        raise ValueError(f"the edge of {ob.name} has no tangent planes")
    if bad.any():
        good = np.flatnonzero(~bad)
        near = good[np.abs(np.flatnonzero(bad)[:, None] - good[None]).argmin(axis=1)]
        N[bad], O[bad], H[bad] = N[near], O[near], H[near]
    return subdseam.Edge(P, t, N, O, H, exact)


def _covered(edge, V, path):
    """The part of a path (seam edges in order) that lies along an open target: what reaches over its ends by more than half an edge is
    left out (unless it lies more beside the end than over it: a border further off). The longest piece of it."""
    if edge.closed:
        return path
    vs = [path[0][0]] + [e[1] for e in path]
    X = V[vs]
    s, side, out = edge.foot(X)
    off = np.linalg.norm(edge.at(s)[0] - X, axis=1)
    L = np.linalg.norm(np.diff(X, axis=0), axis=1)
    near = np.minimum(np.r_[L[:1], L], np.r_[L, L[-1:]])
    ok = (side == 0) | (out <= 0.5 * np.maximum(near, off))
    best, i = [], 0
    while i < len(path):
        j = i
        while j < len(path) and ok[j] and ok[j + 1]:
            j += 1
        if j - i > len(best):
            best = path[i:j]
        i = max(j, i + 1)
    return best


# --------------------------------------------------------------------------- all alignments of a mesh, solved
def _beside(recs):
    """The numbers of the settled areas these alignments border on."""
    return {int(x) for r in recs for x in r.get("beside", ())}


def _runs_of(ob, c, border, recs):
    """{run number: its seam edges in the cage}"""
    src, out = c["own"].source, {r["id"]: [] for r in recs}
    marks = _numbers(ob.data, RUN, 'EDGE')
    at = {(min(a, b), max(a, b)): int(r) for (a, b), r in zip(_edges(ob.data)[marks > 0].tolist(), marks[marks > 0])}
    for a, b in border.seam:
        i, j = int(src[a]), int(src[b])
        r = at.get((min(i, j), max(i, j)))
        if r in out:
            out[r].append((a, b))
    return out


def _places(edge, V, path):
    """{vertex: place on an open target} for a path that reaches over an end of it: its half there drawn together evenly, so that not
    several vertices go to the end point."""
    vs = [path[0][0]] + [e[1] for e in path]
    if vs[0] == vs[-1] or len(vs) < 3:
        return {}
    s, side, out = edge.foot(V[vs])
    p = np.interp(s, np.arange(len(edge.arc)), edge.arc) * edge.length + side * out
    m, done = len(vs) // 2, {}
    for end, half in ((0, range(m + 1)), (-1, range(m, len(vs)))):
        goal = 0.0 if side[end] < 0 else edge.length
        if not side[end] or abs(p[end] - p[m]) <= abs(p[end] - goal):
            continue
        for i in half:
            x = p[m] + (p[i] - p[m]) * (goal - p[m]) / (p[end] - p[m])
            done[vs[i]] = float(np.interp(x / edge.length, edge.arc, np.arange(len(edge.arc))))
    return done


def _group(rec, c, border, run):
    """One run for subdseam.solve."""
    edge = target(rec)
    paths = border.paths(run)
    if rec["projection"] == "UNIFORM" and len(paths) > 1:
        raise ValueError("Uniform takes one stretch of the border, not several")
    run = [e for p in paths for e in p]
    ops = subdseam.operators(c["polys"], len(c["V"]), c["creases"], c["corners"], c["smooth"], [(border.seam[e], *e) for e in run])
    if not len(ops["k"]):
        raise ValueError("no part of the border can be evaluated")
    g = {"ops": ops, "edge": edge, "level": LEVEL[rec["level"]] if edge.N is not None else 0, "rows": border.rows(run), "pull": []}
    X = ops["W"][0] @ c["V"][ops["verts"]]
    if rec["projection"] == "UNIFORM":
        n = len(run)
        f = (ops["k"] + ops["u"]) / n
        ring = run[0][0] == run[-1][1]
        ends = edge.at(np.array([0.0, len(edge.P) - 1.0]))[0]
        if edge.closed or ring:
            if not (edge.closed and ring):
                raise ValueError("a closed border needs a closed edge for Uniform, an open one an open edge")
            s = edge.foot(X)[0]
            p = np.interp(s, np.arange(len(edge.t)), edge.arc)
            step = (np.diff(np.r_[p, p[0]]) + 0.5) % 1.0 - 0.5
            back = step.sum() < 0
            back ^= rec["reverse"]
            off = p[0]
            fr = lambda x: (off + (-x if back else x)) % 1.0
        else:
            back = np.linalg.norm(X[0] - ends[0]) + np.linalg.norm(X[-1] - ends[1]) > np.linalg.norm(X[0] - ends[1]) + np.linalg.norm(X[-1] - ends[0])
            back ^= rec["reverse"]
            fr = lambda x: 1.0 - x if back else x
        g["want"] = edge.spread(fr(f), rec["distribution"])
        g["want_at"] = [[float(edge.spread(np.array([fr(x)]), rec["distribution"])[0]) for x in (k / n, (k + 1) / n)] for k in range(n)]
        if not ring:
            last = len(edge.P) - 1.0
            a, b = np.flatnonzero((ops["k"] == 0) & (ops["u"] == 0.0)), np.flatnonzero((ops["k"] == n - 1) & (ops["u"] == 1.0))
            g["pull"] = [(int(i[0]), last if (j == 1) != back else 0.0) for j, i in enumerate((a, b)) if len(i)]
    elif not edge.closed:
        _s, side, _o = edge.foot(X)
        lone = {v for e in run for v in e if sum(v in x for x in run) == 1}                 # the ends of the run
        for i in np.flatnonzero(side):
            a, b = run[ops["k"][i]]
            if (ops["u"][i] == 0.0 and a in lone) or (ops["u"][i] == 1.0 and b in lone):
                g["pull"].append((int(i), 0.0 if side[i] < 0 else len(edge.P) - 1.0))
        g["place"] = {}
        for p in paths:
            g["place"].update(_places(edge, c["V"], p))
    return g


def _onto(rec, P):
    """Align > Control Cage and Limit Surface: the places of the points on the curve or the surface."""
    from . import sc, surface_tuple
    ob = bpy.data.objects.get(rec["target"])
    if rec["edge"] is None and rec["op"].endswith("curve"):
        edge = target(rec)
        s = edge.nearest(P)
        if rec["projection"] == "UNIFORM" and len(P) > 1:       # as many places as points, in their order along the curve
            f = np.empty(len(P))
            f[np.argsort(s, kind="stable")] = np.linspace(0.0, 1.0, len(P) + (1 if edge.closed else 0))[:len(P)]
            s = edge.spread(f, rec["distribution"])
        return edge.at(s)[0]
    if ob is None:
        raise ValueError(f"{rec['target']} is missing")
    S, out = surface_tuple(ob, world=True), []
    axis = {"X": 0, "Y": 1, "Z": 2}.get(rec["direction"])
    (u0, u1), (v0, v1) = (S[2][S[0]], S[2][-S[0] - 1]), (S[3][S[1]], S[3][-S[1] - 1])
    for p in P:
        u, v, _d = sc.surface_closest(S, tuple(map(float, p)))
        if axis is not None:                                    # along the axis: Newton from the nearest point
            two, good = [i for i in range(3) if i != axis], False
            for _ in range(40):
                D = sc.surface_derivs(S, u, v, 1)
                r = (np.array(D[0][0]) - p)[two]
                if np.linalg.norm(r) < 1e-9 * max(1.0, float(np.abs(p).max())):
                    good = True
                    break
                J = np.stack([np.array(D[1][0])[two], np.array(D[0][1])[two]], axis=1)
                if abs(np.linalg.det(J)) < 1e-14 * max(np.abs(J).max(), 1e-300) ** 2:
                    break
                d = np.linalg.solve(J, -r)
                u, v = min(max(u + d[0], u0), u1), min(max(v + d[1], v0), v1)
            if not good:
                raise ValueError(f"not all points meet {ob.name} along {rec['direction']}")
        out.append(sc.surface_eval(S, [(u, v)])[0][0])
    return np.array(out)


def solve(ob, recs=None):
    """The cage laid along all its targets; True when a vertex moved. Every record gets its "result" (gap in scene units, angle in
    degrees, curvature: the largest difference, of: the surface's largest) or "error"."""
    recs = records(ob) if recs is None else recs
    me = ob.data
    co = _co(me)
    was, to = _get(me, FROM, 'POINT', 'FLOAT_VECTOR', len(co), 3), _get(me, TO, 'POINT', 'FLOAT_VECTOR', len(co), 3)
    base = co.copy()
    if was is not None and to is not None:
        same = (co == to).all(axis=1)                           # (what somebody moved since starts from where it is now)
        base[same] = was[same]
    c = read(ob)
    M = np.array(ob.matrix_world, dtype=np.float64)
    Y = base.astype(float) @ M[:3, :3].T + M[:3, 3]
    points = _numbers(me, POINTS, 'POINT')
    for r in recs:
        r.pop("error", None)
        if r["mode"] in BY_POINT:
            i = np.flatnonzero(points == r["id"])
            try:
                if not len(i):
                    raise ValueError("its points are gone")
                if r["mode"] == "CVS":
                    Y[i] = _onto(r, Y[i])
                else:
                    Y = subdseam.to_limits(c["polys"], c["own"], Y, c["creases"], c["corners"], c["smooth"], i, lambda X: _onto(r, X))
                r["result"] = {"points": len(i)}
            except ValueError as e:
                r["error"] = str(e)
    c["V"] = c["own"].points(Y)
    border = Border(c, _beside(recs))
    runs, groups, free, done = _runs_of(ob, c, border, recs), [], set(), []
    row = _numbers(me, ROW, 'FACE')
    for r in recs:
        if r["mode"] in BY_POINT:
            continue
        try:
            if not runs[r["id"]]:
                raise ValueError("its border is gone from the mesh")
            g = _group(r, c, border, runs[r["id"]])
        except ValueError as e:
            r["error"] = str(e)
            continue
        src, rows = c["own"].source, g["rows"]
        free |= {int(src[v]) for e in rows["edges"] + rows["ends"] for v in e}
        if g["level"] >= 1:
            free |= {int(src[q]) for _v, q in rows["first"]}
        if g["level"] >= 2:
            free |= {int(src[q]) for _v, q in rows["beyond"]}
        groups.append(g)
        done.append(r)
    if row.any() and groups and c["strip"].any():
        ties = border.made(c["strip"])
        free |= {int(c["own"].source[w]) for w, _p, _q in ties}
        groups[0]["rows"]["made"] = ties
    if any("error" in r for r in recs):                         # what cannot be solved now keeps its shape
        keep = [i for i in range(len(co)) if i not in free and not (points[i] and any(r["id"] == points[i] and "error" not in r for r in recs))]
        Y[keep] = co[keep].astype(float) @ M[:3, :3].T + M[:3, 3]
    if groups:
        Y = subdseam.solve(groups, c["own"], Y, free)
    V = c["own"].points(Y)
    for g, r in zip(groups, done):
        gap, ang, curv, ref = subdseam.measure(g["ops"], V, g["edge"])
        r["result"] = {"edges": len(g["rows"]["edges"]), "gap": gap, "angle": ang, "curvature": curv, "of": ref, "stars": _stars(border, g)}
        if g["level"] >= 2 and not all(e not in border.out for e in g["rows"]["edges"]):
            r["result"]["open"] = True
    inv = np.linalg.inv(M)
    new = (Y @ inv[:3, :3].T + inv[:3, 3]).astype(np.float32)
    if not np.isfinite(new).all():
        raise ValueError("the border could not be solved")
    size = max(float(np.ptp(co, axis=0).max()), 1e-12)
    if np.abs(new - co).max(initial=0.0) <= 1e-6 * size and was is not None:
        return False
    me.vertices.foreach_set("co", new.ravel())
    _set(me, FROM, 'POINT', 'FLOAT_VECTOR', base)
    _set(me, TO, 'POINT', 'FLOAT_VECTOR', _co(me))
    me.update()
    ob.update_tag()
    return True


def _stars(border, g):
    """How many vertices of the border there have a number of faces that spoils G1 or G2 (more than 2 at an open border, not 4 inside)."""
    rim = {v for e in border.out for v in e}
    n = lambda v: len(border.shown.get(v, ())) + len(border.hidden.get(v, ()))
    return sum(n(v) > 2 if v in rim else n(v) != 4 for v in {v for e in g["rows"]["edges"] for v in e})


# --------------------------------------------------------------------------- a row of faces beyond the border (G2)
def add_row(ob, run_id, border, run):
    """Faces beyond the open border that the run is a part of, from corner to corner, each vertex opposite to the first row
    inside: the surface stays as it is. They are left out of the display like a settled area. False: there is a row already."""
    from . import subdsettle
    want = {e for e in run if e in border.out}
    if not want:
        return False
    src, on = border.c["own"].source, {v for e in run for v in e}
    left = [ch for ch in border.sides()]
    chains = []
    for ch in left:
        cut = [i for i, (a, _b) in enumerate(ch) if i and len(border.shown.get(a, ())) != 2 and a not in on]     # (stars end it as well)
        cut = [0, *cut, len(ch)]
        chains += [ch[i:j] for i, j in zip(cut, cut[1:])]
    chains = [[e for e in ch if e in border.out] for ch in chains if want & set(ch)]
    V = _co(ob.data).astype(float)
    M = np.array(ob.matrix_world, dtype=np.float64)
    inv = np.linalg.inv(M)
    P = border.c["V"] @ inv[:3, :3].T + inv[:3, 3]
    number = subdsettle._next_number(ob)
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    own = list(bm.verts)
    marks = bm.faces.layers.int.get(MARKS) or bm.faces.layers.int.new(MARKS)
    row = bm.faces.layers.int.get(ROW) or bm.faces.layers.int.new(ROW)
    flip = np.linalg.det(M[:3, :3]) < 0.0
    fs, vs = [], []
    try:
        def face(ring, like):
            f = bm.faces.new(ring[::-1] if flip else ring)
            f.smooth = like.smooth
            f.material_index = like.material_index
            f[marks], f[row] = number, run_id
            fs.append(f)
        for ch in chains:
            new = {}
            along = {v for e in ch for v in e}
            for v in [ch[0][0]] + [e[1] for e in ch]:
                if v in new:
                    continue
                opp = [q for q in border.neighbours(v, border.shown[v]) if q not in along or (q, v) not in ch and (v, q) not in ch]
                opp = [q for q in opp if (v, q) not in border.seam and (q, v) not in border.seam] or opp
                q = np.mean([P[q] for q in opp], axis=0) if opp else P[v]
                x = 2.0 * P[v] - q
                if not border.c["own"].plain:                   # (on the Mirror's plane)
                    L = inv[:3, :3] @ border.c["own"].L[v] @ M[:3, :3]
                    t = inv[:3, :3] @ (border.c["own"].L[v] @ M[:3, 3] + border.c["own"].t[v]) + inv[:3, 3]
                    x = L @ x + t
                new[v] = bm.verts.new(x)
                vs.append(new[v])
            for a, b in ch:
                va, vb = own[int(src[a])], own[int(src[b])]
                e = bm.edges.get((va, vb))
                face([vb, va, new[a], new[b]], e.link_faces[0])
        _corners(bm, row)
        bm.to_mesh(ob.data)
    finally:
        bm.free()
    ob.data.update()
    # the attributes FROM / TO of the new vertices: where they are
    co = _co(ob.data)
    for n in (FROM, TO):
        a = _get(ob.data, n, 'POINT', 'FLOAT_VECTOR', len(co), 3)
        if a is not None:
            a[len(V):] = co[len(V):]
            _set(ob.data, n, 'POINT', 'FLOAT_VECTOR', a)
    subdsettle.show_rest(ob)
    return True


def _corners(bm, row):
    """Two rows that meet at a corner of the mesh: a face between them, else the corner would become a point with three edges less."""
    for v in list(bm.verts):
        mine = [f for f in v.link_faces if f[row]]
        if len(mine) != 2 or len(v.link_faces) != 3:
            continue
        ends = [e for e in v.link_edges if len(e.link_faces) == 1 and e.link_faces[0][row]]
        if len(ends) != 2:
            continue
        wa, wb = (e.other_vert(v) for e in ends)
        z = bm.verts.new(wa.co + wb.co - v.co)
        f = ends[0].link_faces[0]                               # its direction on wa -> v or v -> wa, the new face the other one
        lp = next(x for x in f.loops if x.edge == ends[0])
        new = bm.faces.new([v, wa, z, wb] if lp.vert == wa else [wa, v, wb, z])
        new.smooth, new.material_index = f.smooth, f.material_index
        for ly in bm.faces.layers.int.values():
            new[ly] = f[ly]


def remove_row(ob, run_id):
    """The faces put beyond the border for this run taken away again."""
    from . import subdsettle
    row = _numbers(ob.data, ROW, 'FACE')
    if not (row == run_id).any():
        return
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    ly = bm.faces.layers.int.get(ROW)
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f[ly] == run_id], context='FACES')
    bm.to_mesh(ob.data)
    bm.free()
    ob.data.update()
    if not _numbers(ob.data, ROW, 'FACE').any():
        _drop_attributes(ob.data, [ROW])
    subdsettle.show_rest(ob)


# --------------------------------------------------------------------------- history
def follow(names):
    """The objects `names` changed: the meshes laid along them, or changed themselves, are solved again. The names of the meshes
    that moved."""
    from . import REPORT_KEY
    from .history import held
    names, out = set(names), []
    if not names:
        return out
    for ob in [o for o in bpy.data.objects if KEY in o and o.type == 'MESH']:
        recs = records(ob)
        if not recs or not (ob.name in names or any(r["target"] in names for r in recs)) or ob.mode == 'EDIT' or held(ob):
            continue
        try:
            moved = solve(ob, recs)
        except ValueError as e:
            ob[REPORT_KEY] = f"History: {e}"
            continue
        bad = [r["error"] for r in recs if "error" in r]
        if bad:
            ob[REPORT_KEY] = f"History: {bad[0]}"
        elif str(ob.get(REPORT_KEY, "")).startswith("History: "):
            del ob[REPORT_KEY]
        text = json.dumps(recs)
        if ob[KEY] != text:
            ob[KEY] = text
        if moved:
            out.append(ob.name)
    return out


_leading = False


def lead(names):
    """`follow`, and then what was built from the meshes that moved (a mesh hidden by Surface From Subdiv sends no update of its own),
    each mesh once. The names of what was built."""
    global _leading
    if _leading:
        return []
    from .surftools import update_builds_using
    _leading, done, built = True, set(), []
    try:
        moved = follow(names)
        while moved:
            done |= set(moved)
            new = update_builds_using(moved)
            built += new
            moved = [n for n in follow(new) if n not in done]
    finally:
        _leading = False
    return built


def drop(ob, run_id=None):
    """The alignments of a mesh (or one run) forgotten: its shape stays."""
    if ob is None or KEY not in ob:
        return False
    recs = [r for r in records(ob) if run_id is not None and r["id"] != run_id]
    me = ob.data
    if not recs:
        _drop_attributes(me, (RUN, POINTS, FROM, TO))
    else:
        for name, domain in ((RUN, 'EDGE'), (POINTS, 'POINT')):
            v = _numbers(me, name, domain)
            if (v == run_id).any():
                v[v == run_id] = 0
                _set(me, name, domain, 'INT', v)
        _drop_attributes(me, (FROM, TO))                        # (the other runs start from the shape there is now)
    _store(ob, recs)
    return True


def ring(ob, name):
    """Whether the object `name` follows the mesh `ob`, by whatever way."""
    from .menutools import dependency_map
    outs, seen, todo = dependency_map()[1], set(), [ob.name]
    while todo:
        x = todo.pop()
        if x == name:
            return True
        if x not in seen:
            seen.add(x)
            todo += outs.get(x, [])
    return False


def reopen(ob):
    """Query Edit: the tool again on the mesh, its last alignment or the one whose border is picked."""
    from .history import to_call
    recs = records(ob)
    if not recs:
        return False
    sel = np.zeros(len(ob.data.edges), dtype=bool)
    ob.data.edges.foreach_get("select", sel)
    marks = set(_numbers(ob.data, RUN, 'EDGE')[sel].tolist()) - {0}
    rec = next((r for r in recs if marks == {r["id"]}), recs[-1])
    fn = getattr(bpy.ops.surfcore, rec["op"].split(".")[1])
    return 'FINISHED' in fn('EXEC_DEFAULT', True, sc_again=json.dumps({"mesh": ob.name, "run": rec["id"]}), **to_call(rec["op"], rec["options"]))


# --------------------------------------------------------------------------- the tools
def _near_edge(ob, s):
    """The edge of the surface s next to the border of the mesh (or to its edges selected in Edit Mode)."""
    from . import trimedge
    c = read(ob)
    b = Border(c)
    sel = np.zeros(len(ob.data.edges), dtype=bool)
    ob.data.edges.foreach_get("select", sel)
    on = {(min(p), max(p)) for p in _edges(ob.data)[sel].tolist()}
    src = c["own"].source
    mine = [e for e in b.seam if tuple(sorted((int(src[e[0]]), int(src[e[1]])))) in on]
    sides = b.paths(mine) if mine and len(mine) < len(b.seam) else b.sides()
    best = None
    for e in trimedge.edges_of(s):                          # the edge and the side of the border that lie nearest to each other
        P = np.array(trimedge.points(s.name, e, 33))
        if np.linalg.norm(np.diff(P, axis=0), axis=1).sum() <= 0.0:
            continue
        for p in sides:
            X = c["V"][[p[0][0]] + [q[1] for q in p]]
            D = np.linalg.norm(X[:, None] - P[None], axis=2)
            d = max(D.min(axis=0).mean(), D.min(axis=1).mean())
            if best is None or d < best[0]:
                best = (d, e)
    if best is None:
        raise ValueError(f"{ob.name} has no border")
    return best[1]


class _Align:
    """What both tools share."""

    def _draw(self, lay, names):
        for n in names:
            lay.prop(self, n)

    def execute(self, context):
        if context.mode == 'EDIT_MESH':                         # the picked edges or vertices stay picked on the mesh
            for o in cages(context):
                if o.mode == 'EDIT':
                    o.update_from_editmode()
            bpy.ops.object.mode_set(mode='OBJECT')
            if self._target(context, None) is None and context.window is not None and not bpy.app.background:
                getattr(bpy.ops.surfcore, self.sc_name.split(".")[1])('INVOKE_DEFAULT', True)        # wait for the curve or surface
                return {'CANCELLED'}
            return self.execute(context)
        try:
            return self._run(context)
        except ValueError as e:
            self.report({'WARNING'}, f"{self.bl_label}: {e}")
            return {'CANCELLED'}

    def _run(self, context):
        again = json.loads(self.sc_again) if self.sc_again else None
        if again:
            ob = bpy.data.objects.get(again["mesh"])
            old = next((r for r in records(ob) if r["id"] == again["run"]), None)
            if old is None:
                raise ValueError("the alignment is no longer there")
            name, edge = old["target"], old["edge"]
            if self.sc_name.endswith("surface"):                # (by points: the surface; the whole edge: one edge of it)
                edge = "" if self.align in BY_POINT else edge or _near_edge(ob, bpy.data.objects[name])
        else:
            obs = [o for o in cages(context) if "sc_construction" not in o and o.data.polygons]
            if len(obs) != 1:
                raise ValueError("pick one subdivision mesh" if obs else "pick a subdivision mesh first")
            ob, old = obs[0], None
            t = self._target(context, ob)
            if t is None:
                raise ValueError(self.sc_missing)
            name, edge = t
        if ring(ob, name):
            raise ValueError(f"{name} follows {ob.name} (Settle Area with Link, or built from it): it would run after itself. Settle the area without Link")
        recs = records(ob)
        rec = {"id": old["id"] if old else 1 + max([r["id"] for r in recs] + [int(_numbers(ob.data, ROW, 'FACE').max(initial=0))]), "op": self.sc_name, "target": name,
               "edge": edge, "mode": self.align, "level": getattr(self, "continuity", "G0"), "projection": self.projection,
               "distribution": self.distribution, "direction": getattr(self, "direction", "CLOSEST"), "start": self.start, "end": self.end,
               "reverse": self.reverse, "options": self._options()}
        left, sub, was, key = 0, modifier_of(ob), ob.data.copy(), ob.get(KEY)
        try:
            left = self._change(context, ob, rec, old, recs)
        except Exception:                                       # everything as it was
            bm = bmesh.new()
            bm.from_mesh(was)
            bm.to_mesh(ob.data)
            bm.free()
            ob.data.update()
            if key is None:
                ob.pop(KEY, None)
            else:
                ob[KEY] = key
            now = modifier_of(ob)
            if sub is None and now is not None:
                ob.modifiers.remove(now)
            if any(m.type == 'NODES' for m in ob.modifiers):
                from .subdsettle import show_rest
                show_rest(ob)
            raise
        finally:
            bpy.data.meshes.remove(was)
        text, warn = self._text(context, rec, left)
        if not self.create_history:
            drop(ob, rec["id"])
        finish(context, [ob])
        context.view_layer.update()
        self.report({'WARNING'} if warn else {'INFO'}, f"{self.bl_label}: {text}")
        return {'FINISHED'}

    def _options(self):
        from .history import tool_options
        return tool_options(self)

    def _change(self, context, ob, rec, old, recs):
        """The mesh marked, given its row of faces, solved. Returns how many picked edges were left out."""
        left = 0
        if rec["mode"] in BY_POINT:
            if not old:
                sel = np.zeros(len(ob.data.vertices), dtype=bool)
                ob.data.vertices.foreach_get("select", sel)
                if sel.any() and (not sel.all() or isinstance(self, _Fitted)):       # (a surface fitted to all points moves them all)
                    rec["picked"] = np.flatnonzero(sel).tolist()
                else:                                           # none picked: the side of the border next to the curve or surface
                    side = {**rec, "mode": "SURFACE", "projection": "UNIFORM"}
                    if rec["edge"] == "":
                        side["edge"] = _near_edge(ob, bpy.data.objects[rec["target"]])
                    self._border(ob, side, None)
                    rec["picked"] = sorted({v for e in side["picked"] for v in e})
            elif old["mode"] not in BY_POINT:                   # the border it was, now by its points
                on = _edges(ob.data)[_numbers(ob.data, RUN, 'EDGE') == old["id"]]
                rec["picked"] = np.unique(on).tolist()
        else:
            left = self._border(ob, rec, old)
        self._mark(ob, rec, old)
        if old is None:
            recs.append(rec)
        else:
            recs = [rec if r["id"] == rec["id"] else r for r in recs]
        rec.pop("picked", None)
        self._modifier(ob)
        bent = rec["mode"] == "SURFACE" and rec["level"] == "G2"
        if old and not bent:
            remove_row(ob, rec["id"])
        if bent:
            c = read(ob)
            b = Border(c, _beside(recs))
            add_row(ob, rec["id"], b, _runs_of(ob, c, b, [rec])[rec["id"]])
        context.view_layer.update()
        solve(ob, recs)
        if "error" in rec:
            raise ValueError(rec["error"])
        _store(ob, recs)
        return left

    def _border(self, ob, rec, old):
        """The run of border edges: rec["picked"] as pairs of the mesh's own vertices. Returns how many picked edges were left out."""
        if old is not None and old["mode"] == "SURFACE" and (_numbers(ob.data, RUN, 'EDGE') == old["id"]).any():
            return 0                                            # (as it is marked)
        c = read(ob)
        b, edge, src = Border(c), target(rec), c["own"].source
        if not b.seam:
            raise ValueError(f"{ob.name} has no border")
        sel = np.zeros(len(ob.data.edges), dtype=bool)
        ob.data.edges.foreach_get("select", sel)
        on = {(min(p), max(p)) for p in _edges(ob.data)[sel].tolist()}
        mine = [e for e in b.seam if tuple(sorted((int(src[e[0]]), int(src[e[1]])))) in on]
        left = 0
        if mine and len(mine) < len(b.seam):                    # picked in Edit Mode
            paths = b.paths(mine)
            if rec["projection"] == "CLOSEST":
                paths = [_covered(edge, c["V"], p) for p in paths]
                left = len(mine) - sum(len(p) for p in paths)
            run = [e for p in paths for e in p]
        else:                                                   # the side of the border next to the edge
            best = None
            for p in b.sides():
                q = _covered(edge, c["V"], p) if rec["projection"] == "CLOSEST" else p
                if not q:
                    continue
                X = c["V"][[q[0][0]] + [e[1] for e in q]]
                s, _side, _out = edge.foot(X)
                d = float(np.linalg.norm(edge.at(s)[0] - X, axis=1).mean())
                far = float(np.abs(np.diff(s)).sum()) / (len(edge.P) - 1)       # (a side square to the edge has one place on it)
                d += edge.length * max(0.0, 0.2 - far)
                if best is None or d < best[0]:
                    best = (d, q)
            run = best[1] if best else []
        if not run:
            raise ValueError("no part of the border lies along the edge: select its edges in Edit Mode, or use Projection Type Uniform")
        polys = c["polys"]
        on = {(min(e), max(e)) for e in run}
        rec["beside"] = sorted({int(c["marks"][f]) for f in np.flatnonzero(b.hide & ~c["strip"])
                                if any((min(e), max(e)) in on for e in zip(polys[f], polys[f][1:] + polys[f][:1]))})
        rec["picked"] = [tuple(sorted((int(src[a]), int(src[b_])))) for a, b_ in run]
        return left

    def _mark(self, ob, rec, old):
        me, i = ob.data, rec["id"]
        edges, points = _numbers(me, RUN, 'EDGE'), _numbers(me, POINTS, 'POINT')
        if "picked" not in rec:
            return
        edges[edges == i], points[points == i] = 0, 0
        if rec["mode"] in BY_POINT:
            points[rec["picked"]] = i
        else:
            want = set(rec["picked"])
            edges[[j for j, e in enumerate(_edges(me).tolist()) if (min(e), max(e)) in want]] = i
        for name, domain, v in ((RUN, 'EDGE', edges), (POINTS, 'POINT', points)):
            if v.any() or me.attributes.get(name) is not None:
                _set(me, name, domain, 'INT', v)
        recs = [r for r in records(ob) if r["id"] in set(edges.tolist()) | set(points.tolist()) or r["id"] == i]      # (all of it taken over by this run)
        if len(recs) < len(records(ob)):
            _store(ob, recs)

    def _modifier(self, ob):
        """The border is there only with a subdivision modifier that ends at the limit surface."""
        sub = modifier_of(ob)
        if sub is None:
            sub = ob.modifiers.new("Subdivision", 'SUBSURF')
            sub.levels = sub.render_levels = 2
            sub.boundary_smooth = 'PRESERVE_CORNERS'
        sub.use_limit_surface = True
        sub.quality = max(sub.quality, min(10, max(sub.levels, sub.render_levels)))

    def _text(self, context, rec, left):
        from .trimedge import _tolerances
        from .units import mm_per_unit
        r, mm = rec["result"], mm_per_unit(context.scene)
        if rec["mode"] in BY_POINT:
            return f"{r['points']} points{' of the limit surface' if rec['mode'] == 'LIMIT' else ''} on {rec['target']}", False
        pos, ang, curv = _tolerances()
        t, bad = [f"{r['edges']} border edges", f"gap {r['gap'] * mm:.4f} mm"], []
        level = LEVEL[rec["level"]]
        if r["gap"] * mm > pos * 1000.0:
            bad.append("position")
        if level >= 1 and r["angle"] is not None:
            t.append(f"angle {r['angle']:.3f} degrees")
            if r["angle"] > ang:
                bad.append("tangent")
        if level >= 2 and r["curvature"] is not None:
            t.append(f"curvature {r['curvature'] / mm:.2g} 1/mm off (the surface: {r['of'] / mm:.2g})")
            if r["curvature"] > max(curv * r["of"], 1e-6 * mm):
                bad.append("curvature")
        text = ", ".join(t)
        if left:
            text += f"; {left} picked edges beyond the ends of the edge left out"
        if bad:
            text += f"; over the scene's tolerance in {' and '.join(bad)}"
            text += (f": {r['stars']} star point(s) at the border, there G1 and G2 cannot be reached" if r["stars"] else
                     ": more faces along the border (loop cuts) bring it nearer")
        elif r["stars"] and level:
            text += f"; {r['stars']} star point(s) at the border"
        return text, bool(bad or left)


_MODES = [("CVS", "Control Cage", "The points of the cage selected in Edit Mode go onto the curve or surface"),
          ("LIMIT", "Limit Surface", "The selected points move until the subdivision surface at them lies on the curve or surface"),
          ("SURFACE", "Whole Edge", "The subdivision surface meets the curve or the surface's edge all along, on a surface with G0, G1 or G2 "
                                    "(Surfcore's own)")]
_DIRECTION = [("CLOSEST", "Closest", "To the nearest point of the surface"), ("X", "X Axis", ""), ("Y", "Y Axis", ""), ("Z", "Z Axis", "")]
_PROJECTION = [("CLOSEST", "Closest", "Each point goes to the nearest place"),
               ("UNIFORM", "Uniform", "The points are spread evenly over the whole range, as Distribution Type says")]
_DISTRIBUTION = [("PARAMETRIC", "Parametric", "Spread by the edge's parameter"),
                 ("ARC", "Arc Length", "Spread by its length")]


class SURFCORE_OT_subdiv_align_curve(_Align, bpy.types.Operator):
    """Subdiv Align Curve: the border of a subdivision mesh follows a curve. Select the border's edges in Edit Mode first, or the side
    next to the curve is taken"""
    bl_idname = sc_name = "surfcore.subdiv_align_curve"         # (Blender writes bl_idname anew)
    bl_label = "Subdiv Align Curve"
    bl_options = {'REGISTER', 'UNDO'}
    sc_edit_mode = True
    sc_missing = "pick the curve as well"
    align: EnumProperty(name="Align", items=_MODES, default="CVS")
    projection: EnumProperty(name="Projection Type", items=_PROJECTION, default="CLOSEST")
    distribution: EnumProperty(name="Distribution Type", items=_DISTRIBUTION, default="PARAMETRIC")
    start: FloatProperty(name="Start", default=0.0, min=0.0, max=1.0, description="Modify Range: where on the curve the part to align to starts")
    end: FloatProperty(name="End", default=1.0, min=0.0, max=1.0, description="Modify Range: where on the curve the part to align to ends")
    reverse: BoolProperty(name="Reverse", default=False, description="Uniform: along the curve the other way round")
    create_history: BoolProperty(name="Create History", default=True, description="The mesh follows the curve")
    sc_again: StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})       # Query Edit: {"mesh", "run"}

    def draw(self, context):
        self._draw(self.layout, ["align", "projection"] + (["distribution", "reverse"] if self.projection == "UNIFORM" and self.align == "SURFACE"
                                                           else ["distribution"] if self.projection == "UNIFORM" else []) + ["start", "end", "create_history"])

    def _target(self, context, ob):
        from .curves import is_sc_curve
        from .prompts import _picked_inputs
        cs = [o for o in _picked_inputs(context) if is_sc_curve(o)]
        return (cs[-1].name, None) if cs else None


class SURFCORE_OT_subdiv_align_surface(_Align, bpy.types.Operator):
    """Subdiv Align Surface: the border of a subdivision mesh follows a surface's edge with G0, G1 or G2. Select the border's edges in
    Edit Mode first, or the side next to the surface is taken; the surface's edge: Pick > Edge, or the nearest one"""
    bl_idname = sc_name = "surfcore.subdiv_align_surface"
    bl_label = "Subdiv Align Surface"
    bl_options = {'REGISTER', 'UNDO'}
    sc_edit_mode = True
    sc_missing = "pick the surface, or its edge with Pick > Edge, as well"
    align: EnumProperty(name="Align", items=_MODES, default="CVS")
    continuity: EnumProperty(name="Continuity", items=[
        ("G0", "G0 Position", "The border lies on the edge"), ("G1", "G1 Tangent", "... in the surface's tangent planes"),
        ("G2", "G2 Curvature", "... with its curvature: a row of faces under the surface is added, hidden in the display")], default="G1")
    projection: EnumProperty(name="Projection Type", items=_PROJECTION, default="CLOSEST")
    distribution: EnumProperty(name="Distribution Type", items=_DISTRIBUTION, default="PARAMETRIC")
    direction: EnumProperty(name="Projection Direction", items=_DIRECTION, default="CLOSEST")
    start: FloatProperty(name="Start", default=0.0, min=0.0, max=1.0, description="Where on the edge the part to align to starts")
    end: FloatProperty(name="End", default=1.0, min=0.0, max=1.0, description="Where on the edge the part to align to ends")
    reverse: BoolProperty(name="Reverse", default=False, description="Uniform: along the edge the other way round")
    create_history: BoolProperty(name="Create History", default=True, description="The mesh follows the surface")
    sc_again: StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})       # Query Edit: {"mesh", "run"}

    def draw(self, context):
        self._draw(self.layout, ["align"] + (["direction"] if self.align in BY_POINT else ["continuity", "projection"] + (
            ["distribution", "reverse"] if self.projection == "UNIFORM" else []) + ["start", "end"]) + ["create_history"])

    def _target(self, context, ob):
        """(surface, edge); the edge "" stands for the surface itself (Align > Control Cage, Limit Surface)."""
        from . import is_surface
        from .edges import picked
        from .prompts import _picked_inputs
        there = [e for e in picked(context.scene) if is_surface(bpy.data.objects.get(e[0]))]
        ss = [o for o in _picked_inputs(context) if is_surface(o)]
        if self.align in BY_POINT:
            return (ss[-1].name, "") if ss else (there[-1][0], "") if there else None
        if there:
            return tuple(there[-1])
        if not ss:
            return None
        if ob is None:
            return ss[-1].name, ""
        return ss[-1].name, _near_edge(ob, ss[-1])


def _row(ob, picked):
    """The picked vertices as one row along the edges of the cage, end to end."""
    on, near = set(picked), {v: [] for v in picked}
    for a, b in _edges(ob.data).tolist():
        if a in on and b in on:
            near[a].append(b)
            near[b].append(a)
    ends = sorted(v for v in near if len(near[v]) == 1)
    if len(on) < 3 or len(ends) != 2 or any(len(n) > 2 for n in near.values()):
        raise ValueError("select one row of at least 3 points in Edit Mode, joined by edges and with two ends")
    row = [ends[0]]
    while len(row) < len(on):
        n = [v for v in near[row[-1]] if len(row) < 2 or v != row[-2]]
        if not n:
            raise ValueError("the selected points are not one row")
        row.append(n[0])
    return row


def fit_row(P, degree):
    """CVs of the curve with one span through the first and the last point, the others by least squares at their chord lengths
    (Alias 2027.1's Generate Curve, exact for degrees 2 and 5)."""
    from math import comb
    P = np.asarray(P, float)
    d = np.linalg.norm(np.diff(P, axis=0), axis=1)
    if d.sum() <= 0:
        raise ValueError("the points lie in one place")
    t = np.concatenate([[0.0], np.cumsum(d)]) / d.sum()
    B = np.stack([comb(degree, i) * t ** i * (1.0 - t) ** (degree - i) for i in range(degree + 1)], axis=1)
    if degree == 1:
        return P[[0, -1]]
    inner = np.linalg.lstsq(B[:, 1:-1], P - B[:, [0]] * P[0] - B[:, [-1]] * P[-1], rcond=None)[0]
    return np.vstack([P[0], inner, P[-1]])


def _bernstein(t, k=0):
    """The four cubic Bernstein functions (k: their k-th derivative) at the parameters t, one row each."""
    from math import comb
    t = np.asarray(t, float)
    B = lambda n, i: comb(n, i) * t ** i * (1.0 - t) ** (n - i) if 0 <= i <= n else np.zeros_like(t)
    if k == 0:
        return np.stack([B(3, i) for i in range(4)], axis=1)
    if k == 1:
        return 3.0 * np.stack([B(2, i - 1) - B(2, i) for i in range(4)], axis=1)
    return 6.0 * np.stack([B(1, i - 2) - 2.0 * B(1, i - 1) + B(1, i) for i in range(4)], axis=1)


def _feet(C, P, t, rounds=20):
    """The parameters of the points' feet on the bicubic patch C (4 x 4 x 3), by Newton steps from t; a point that a step would take farther
    away keeps what it has, none leaves the patch."""
    at = lambda q, k, l: np.einsum("ni,nj,ijc->nc", _bernstein(q[:, 0], k), _bernstein(q[:, 1], l), C)
    far = lambda q: ((at(q, 0, 0) - P) ** 2).sum(axis=1)
    d = far(t)
    for _ in range(rounds):
        r, Su, Sv = at(t, 0, 0) - P, at(t, 1, 0), at(t, 0, 1)
        dot = lambda x, y: (x * y).sum(axis=1)
        guu, gvv = dot(Su, Su) + dot(r, at(t, 2, 0)), dot(Sv, Sv) + dot(r, at(t, 0, 2))
        guv, bu, bv = dot(Su, Sv) + dot(r, at(t, 1, 1)), dot(r, Su), dot(r, Sv)
        det = guu * gvv - guv ** 2
        ok = np.abs(det) > 1e-12 * (np.abs(guu * gvv) + guv ** 2 + 1e-300)
        step = np.where(ok[:, None], np.stack([bu * gvv - bv * guv, bv * guu - bu * guv], axis=1) / np.where(ok, det, 1.0)[:, None], 0.0)
        new = np.clip(t - step, 0.0, 1.0)
        dn = far(new)
        good = dn <= d * (1 + 1e-12)
        done = float(np.abs(new[good] - t[good]).max(initial=0.0))
        t, d = np.where(good[:, None], new, t), np.where(good, dn, d)
        if done < 1e-13:
            break
    return t


def fit_patch(P, degree, cm=None):
    """CVs (u the outer loop) of the surface of one span each way nearest to the points as Alias 2027.1's Generate Srf (four recordings within 0.0003 mm,
    alias_check/SUBDIV_ALIGN_2027.md): parameters along the points' two longest principal axes, the range 5 % longer at each end; a cubic
    fitted with much smoothing, the points' feet on it as new parameters, the cubic fitted again with very little; degree 2 and 1 reduced from it with
    the corners kept. cm: centimetres per unit of P (None: the scene's), the smoothing goes by real lengths."""
    P = np.asarray(P, float)
    if cm is None:
        from . import mm_per_unit
        cm = mm_per_unit(bpy.context.scene) / 10.0
    mid = P.mean(axis=0)
    _U, w, E = np.linalg.svd(P - mid, full_matrices=False)
    if len(P) < 3 or w[1] <= 1e-9 * w[0]:
        raise ValueError("the points lie on one line")
    E = np.array([e * (np.sign(e[np.abs(e).argmax()]) or 1.0) for e in E[:2]])
    q = (P - mid) @ E.T
    lo, size = q.min(axis=0), np.ptp(q, axis=0)
    lo, size = lo - 0.05 * size, 1.1 * size
    g = np.arange(4) / 3.0
    flat = np.array([mid + (lo[0] + a * size[0]) * E[0] + (lo[1] + b * size[1]) * E[1] for a in g for b in g])
    # the bending energy (Suu^2 + 2 Suv^2 + Svv^2 in real lengths) at 4 x 4 places, their mean
    F = [_bernstein((np.arange(4) + 0.5) / 4.0, k) for k in range(3)]
    a, b = size * cm
    bend = np.vstack([np.kron(F[i], F[j]) * m / 4.0 for i, j, m in ((2, 0, a ** -2), (1, 1, 2 ** 0.5 / (a * b)), (0, 2, b ** -2))])

    def fit(t, weight):
        A = np.vstack([np.einsum("ni,nj->nij", _bernstein(t[:, 0]), _bernstein(t[:, 1])).reshape(len(P), -1), weight ** 0.5 * bend])
        R = np.vstack([P, np.zeros((len(bend), 3))]) - A @ flat
        return (flat + np.linalg.lstsq(A, R, rcond=1e-3)[0]).reshape(4, 4, 3)
    n = len(P)
    t = (q - lo) / size
    C = fit(_feet(fit(t, 0.889 * (n + 1)), P, t), 0.0016 / 9.0 * n ** 0.5)
    R = {3: np.eye(4), 2: np.array([[1, 0, 0, 0], [-0.25, 0.75, 0.75, -0.25], [0, 0, 0, 1.0]]), 1: np.eye(4)[[0, 3]]}[degree]
    return np.einsum("ai,bj,ijk->abk", R, R, C).reshape(-1, 3)


class _Fitted(_Align):
    """The buttons that fit a curve or a surface to the selected points themselves."""
    start, end, reverse, sc_again = 0.0, 1.0, False, ""

    @classmethod
    def poll(cls, context):
        o = context.active_object
        return o is not None and o.type == 'MESH' and "sc_surface" not in o and "sc_curve" not in o

    def _options(self):
        return {"align": self.align, "projection": self.projection, "distribution": self.distribution, "start": 0.0, "end": 1.0, "reverse": False,
                "create_history": True}

    def _points(self, ob, order):
        """World points of the selected vertices (order: their order from the selected indices); Limit Surface: their limit positions."""
        sel = np.zeros(len(ob.data.vertices), dtype=bool)
        ob.data.vertices.foreach_get("select", sel)
        on = order(np.flatnonzero(sel).tolist())
        M = np.array(ob.matrix_world, dtype=np.float64)
        P = _co(ob.data).astype(float) @ M[:3, :3].T + M[:3, 3]
        if self.align != "LIMIT":
            return P[on]
        c, seen = read(ob), []
        subdseam.to_limits(c["polys"], c["own"], P, c["creases"], c["corners"], c["smooth"], on, lambda X: (seen.append(X), X)[1])
        return seen[0]

    def _target(self, context, ob):
        if ob is None:                                          # (Edit Mode's first look: nothing to wait for)
            return "", None
        keep, act = list(context.selected_objects), context.view_layer.objects.active
        o = self._make(context, ob)
        for x in context.selected_objects:
            x.select_set(x in keep)
        context.view_layer.objects.active = act
        context.view_layer.update()
        self._made, self._mesh = o.name, ob.name
        return o.name, self.sc_edge

    def _run(self, context):
        self._made, self._mesh, ok = "", "", False
        try:
            r = super()._run(context)
            ok = True
        finally:
            o = bpy.data.objects.get(self._made)
            if o is not None and not (ok and self.generate):
                if ok:
                    ob = bpy.data.objects.get(self._mesh)
                    rec = next((x for x in records(ob) if x["target"] == o.name), None) if ob is not None else None
                    if rec is not None:
                        drop(ob, rec["id"])
                for ch in list(o.children):
                    bpy.data.objects.remove(ch, do_unlink=True)
                bpy.data.objects.remove(o, do_unlink=True)
        return r


class SURFCORE_OT_subdiv_align_row(_Fitted, bpy.types.Operator):
    """Subdiv Align Curve's buttons Align and Generate Curve: a row of points selected in Edit Mode goes onto the curve fitted through it"""
    bl_idname = "surfcore.subdiv_align_row"
    bl_label = "Subdiv Align Row"
    bl_options = {'REGISTER', 'UNDO'}
    sc_name = "surfcore.subdiv_align_curve"                     # (Generate Curve: Query Edit opens the tool with the curve)
    sc_edge = None
    generate: BoolProperty(name="Generate Curve", default=False, description="The curve stays, and the points follow it (Create History)",
                           options={'SKIP_SAVE'})
    align: EnumProperty(name="Align", items=_MODES[:2], default="CVS")
    approximation: EnumProperty(name="Approximation", items=[(str(i), f"Degree {i}", "") for i in (5, 4, 3, 2, 1)], default="2",
                                description="The degree of the curve, one span")
    projection: EnumProperty(name="Projection Type", items=_PROJECTION, default="CLOSEST")
    distribution: EnumProperty(name="Distribution Type", items=_DISTRIBUTION, default="PARAMETRIC")
    create_history: BoolProperty(name="Create History", default=True, description="The mesh follows the curve")

    def draw(self, context):
        self._draw(self.layout, ["generate", "align", "approximation", "projection"] + (["distribution"] if self.projection == "UNIFORM" else [])
                   + (["create_history"] if self.generate else []))

    def _make(self, context, ob):
        from .curveedit import new_curve
        n = int(self.approximation)
        C = fit_row(self._points(ob, lambda on: _row(ob, on)), n)
        return new_curve(context, "spline", (n, [0.0] * (n + 1) + [1.0] * (n + 1), [tuple(map(float, p)) for p in C], [1.0] * (n + 1)))


class SURFCORE_OT_subdiv_align_patch(_Fitted, bpy.types.Operator):
    """Subdiv Align Surface's buttons Align and Generate Surface: the points selected in Edit Mode go onto the surface fitted to them"""
    bl_idname = "surfcore.subdiv_align_patch"
    bl_label = "Subdiv Align Points"
    bl_options = {'REGISTER', 'UNDO'}
    sc_name = "surfcore.subdiv_align_surface"                   # (Generate Surface: Query Edit opens the tool with the surface)
    sc_edge = ""
    projection, distribution = "CLOSEST", "PARAMETRIC"
    generate: BoolProperty(name="Generate Surface", default=False, description="The surface stays, and the points follow it (Create History)",
                           options={'SKIP_SAVE'})
    align: EnumProperty(name="Align", items=_MODES[:2], default="CVS")
    approximation: EnumProperty(name="Approximation", items=[(str(i), f"Degree {i}", "") for i in (3, 2, 1)], default="3",
                                description="The degree of the surface, one span each way")
    direction: EnumProperty(name="Projection Direction", items=_DIRECTION, default="CLOSEST")
    create_history: BoolProperty(name="Create History", default=True, description="The mesh follows the surface")

    def draw(self, context):
        self._draw(self.layout, ["generate", "align", "approximation", "direction"] + (["create_history"] if self.generate else []))

    def _options(self):
        return {**super()._options(), "direction": self.direction}

    def _make(self, context, ob):
        from . import create_cage, rebuild_display
        n = int(self.approximation)
        C = fit_patch(self._points(ob, lambda on: on), n)
        K = [0.0] * (n + 1) + [1.0] * (n + 1)
        o = create_cage("surface", (n, n, K, K, n + 1, n + 1, [tuple(map(float, p)) for p in C], None), [context.collection])
        rebuild_display(o)
        return o


def _edit_menu(self, context):
    """Edit Mode's right-click menu (vertices, edges)."""
    if context.tool_settings.mesh_select_mode[2]:
        return
    lay = self.layout
    lay.separator()
    lay.operator_context = 'INVOKE_DEFAULT'
    lay.operator("surfcore.subdiv_align_curve", icon='MOD_CURVE')
    lay.operator("surfcore.subdiv_align_row", text="Subdiv Align Curve: Align").generate = False
    lay.operator("surfcore.subdiv_align_row", text="Subdiv Align Curve: Generate Curve").generate = True
    lay.operator("surfcore.subdiv_align_surface", icon='SURFACE_NSURFACE')
    lay.operator("surfcore.subdiv_align_patch", text="Subdiv Align Surface: Align").generate = False
    lay.operator("surfcore.subdiv_align_patch", text="Subdiv Align Surface: Generate Surface").generate = True


CLASSES = (SURFCORE_OT_subdiv_align_curve, SURFCORE_OT_subdiv_align_surface, SURFCORE_OT_subdiv_align_row, SURFCORE_OT_subdiv_align_patch)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))
    bpy.types.VIEW3D_MT_edit_mesh_context_menu.append(_edit_menu)


def unregister():
    bpy.types.VIEW3D_MT_edit_mesh_context_menu.remove(_edit_menu)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
