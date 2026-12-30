# SPDX-License-Identifier: GPL-3.0-or-later
"""Qcheck > Unify Object Normals (Surfcore's own, user request 2026-12-30; Alias: Unify Surface Orientation, where every surface is picked and
the first one sets the side, surfedit.py). One click on a surface takes its whole object, all its normals are made to agree and turned to the
outside; Flip All, or the tool once more on the same object, turns everything to the other side.

    members(context, obs)     the surfaces of the objects that `obs` belong to: the group a surface sits in (grouping.inner_group, never the
                              imported file); one in no group: everything joined to it along edges
    analyse(obs, mm)          which of them have to be turned round (Result)
    turn_all(obs)             their geometry turned round, all at once

Sides. Along a common edge (0.2 mm, as Alias) two surfaces agree when their boundaries, each with its surface on the left, run against each
other (core: sides.rs). The best contacts are taken first (long, smooth). Where more
than two surfaces meet at an edge (bodies of one object that touch, a rib on a sheet) the edge does not tell which belong together: there each
run of surfaces is asked by itself which of its sides is outside, by counting what rays meet; only those without an answer go by the edge.
Where one surface lies on another, single ones are turned round when that makes the winding number beside them whole, as it is around closed bodies.
Free edges up to 10 mm apart join sets in the same way: panels with a gap, the two skins of a sheet. Short touches come last;
where both surfaces go the same way from there they overlap like shingles and get the same side.
Which side of a set is the outside is found from
  * how far it closes round itself: the winding number at points on it (0.5 closed, 0 flat). From 0.25 on this decides alone;
  * else from which side it is seen more, among everything of the object (rays, as Ambient Occlusion);
  * else the bulging side (the winding number again), else what lies beside it. What is still open keeps the side most of it had and is reported.

History. Turning the geometry exchanges the edges U0 and U1 and the side an offset goes to: what is built from the surface would become
something else, and a tool that builds the surface again puts its own direction back. Such surfaces keep their geometry and are only shown from
the other side (visual.py), unless Delete History is on."""
import hashlib
import json

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, StringProperty

NEAR_MM, GAP_MM = 0.2, 10.0         # edges closer than this are common ones (Alias) / join sets when nothing is nearer
POINTS, DIRECTIONS = 192, 64        # samples of a set, rays of a sample to each side
CLOSED, SEEN, BULGE = 0.5, 0.1, 0.01        # from where on each sign decides (twice the winding number; difference / sum of the open shares)
_cache = {"key": None, "result": None}
_last = {"state": None}             # the surfaces as the tool left them: started again on them it turns them all


# --------------------------------------------------------------------------- what belongs to the object

def _boxes(obs):
    """World boxes (n, 2, 3) of the surfaces' displays."""
    from . import cage_array, display_child
    out = np.empty((len(obs), 2, 3))
    for i, o in enumerate(obs):
        d = display_child(o)
        P = np.array(d.bound_box if d is not None and d.type == 'MESH' and len(d.data.vertices) else cage_array(o), dtype=np.float64).reshape(-1, 3)
        M = np.array(o.matrix_world)
        P = P @ M[:3, :3].T + M[:3, 3]
        out[i] = P.min(axis=0), P.max(axis=0)
    return out


def _joined(obs, start, tol):
    """The surfaces among `obs` joined to those with the numbers `start` along edges."""
    B, todo = _boxes(obs), list(start)
    near = np.zeros(len(obs), bool)
    near[todo] = True
    while todo:                                           # (first by their boxes only: most of a large file falls away)
        i = todo.pop()
        new = np.flatnonzero(~near & (B[:, 0] <= B[i, 1] + tol).all(axis=1) & (B[:, 1] >= B[i, 0] - tol).all(axis=1))
        near[new] = True
        todo += new.tolist()
    ids = np.flatnonzero(near).tolist()
    links = {}
    for m in _meets([obs[i] for i in ids], tol, 0.0)[0]:
        links.setdefault(ids[m[0]], []).append(ids[m[1]])
        links.setdefault(ids[m[1]], []).append(ids[m[0]])
    got, todo = set(start), list(start)
    while todo:
        for j in links.get(todo.pop(), ()):
            if j not in got:
                got.add(j)
                todo.append(j)
    return [obs[i] for i in sorted(got)]


def members(context, obs):
    from . import is_surface, mm_per_unit
    from .grouping import _below, children_table, file_of, inner_group

    def takes(o):
        return is_surface(o) and o.library is None and o.visible_get()
    kids, out, alone = children_table(), {}, {}
    for o in obs:
        g = inner_group(o)
        if g is not None:
            if g not in out:
                out[g] = [m for m in _below(g, kids) if takes(m)]
        elif takes(o):
            alone.setdefault(file_of(o), []).append(o)
    got = {}
    for f, picked in alone.items():
        around = [o for o in context.scene.objects if takes(o) and (o in picked or file_of(o) == f and inner_group(o) is None)]
        at = {o: i for i, o in enumerate(around)}
        got.update(dict.fromkeys(_joined(around, [at[o] for o in picked if o in at], NEAR_MM / mm_per_unit(context.scene))))
    for g in out.values():
        got.update(dict.fromkeys(g))
    return list(got)


# --------------------------------------------------------------------------- the sides

class Result:
    """turn: per surface, whether its geometric normal has to be turned round; sets: connected sets; unclear: how many of them have no
    clear outer side; conflicts: [(name, name)] of surfaces that touch and cannot agree."""

    def __init__(self, turn, sets, unclear, conflicts):
        self.turn, self.sets, self.unclear, self.conflicts = turn, sets, unclear, conflicts


class _Signs:
    """Sets joined with a sign: union-find with the parity to the root; `turned`: single ones turned round afterwards."""

    def __init__(self, n):
        self.up, self.odd, self.turned = list(range(n)), [False] * n, [False] * n

    def root(self, i):
        path, turned = [], self.turned[i]
        while self.up[i] != i:
            path.append(i)
            i = self.up[i]
        odd = False
        for p in reversed(path):
            odd ^= self.odd[p]
            self.up[p], self.odd[p] = i, odd
        return i, odd ^ turned

    def join(self, a, b, differ):
        """True: a and b fit together as said (joined now or before)."""
        (ra, pa), (rb, pb) = self.root(a), self.root(b)
        if ra == rb:
            return (pa ^ pb) == differ
        self.up[rb], self.odd[rb] = ra, pa ^ pb ^ differ
        return True


def _whole(W, tries):
    """W: the winding number at points just in front of surfaces and then just behind them, in the shares of single surfaces (the last column:
    of all others). Which of them to turn round (lists of columns in `tries`) so that it is whole everywhere, nowhere below 0 and at
    least 1 on one side, with as little lying in each other as possible; none when it does not become whole (open surfaces)."""
    W, m = W.copy(), len(W) // 2
    if W.sum(axis=1).mean() < 0.0:                        # (all of it inside out so far: decided later)
        W = -np.concatenate([W[m:], W[:m]])
    v = W.sum(axis=1)
    apart = lambda v: np.abs(v - np.round(v)).sum(axis=0)

    def cost(v):                                          # (a surface turned round has its front where its back was: the lower, the higher one)
        low, high = np.minimum(v[:m], v[m:]), np.maximum(v[:m], v[m:])
        return apart(v) + (2.0 * np.maximum(0.0, -0.05 - low) + 2.0 * np.maximum(0.0, 0.5 - high) + 0.03 * np.maximum(0.0, low + high)).sum(axis=0)
    now, turned = float(cost(v)), set()
    for _i in range(2 * len(tries)):
        D = np.stack([W[:, t].sum(axis=1) for t in tries], axis=1)
        new = cost(v[:, None] - 2.0 * D)
        j = int(np.argmin(new))
        if new[j] > now - 0.2:
            break
        v, now = v - 2.0 * D[:, j], float(new[j])
        turned ^= {int(c) for c in tries[j]}
        W[:, tries[j]] *= -1.0
    return sorted(turned) if apart(v) < 0.05 * len(v) and (np.maximum(v[:m], v[m:]) > 0.5).mean() > 0.9 else []


def _meets(obs, tol, wide):
    from . import sc
    from .surfedit import current_loops, sworld
    return sc.face_meets([(sworld(o), [[(float(p[0]), float(p[1])) for p in lp] for lp in current_loops(o)]) for o in obs], tol, wide)


_grids = {}         # (cells in u, in v, step) -> triangles of a grid's points


def _grid(nu, nv, step):
    """(which of the points, triangles between them) of an untrimmed surface's display; step 2 or 4: only every so many rows."""
    key = nu, nv, step
    if key not in _grids:
        i, j = (np.arange(0, m + 1, step) if m % step == 0 else np.arange(m + 1) for m in (nu, nv))
        at = np.arange(len(i) * len(j)).reshape(len(i), len(j))
        a, b, c, d = (x.reshape(-1) for x in (at[:-1, :-1], at[1:, :-1], at[1:, 1:], at[:-1, 1:]))
        _grids[key] = (i[:, None] * (nv + 1) + j[None]).reshape(-1), np.concatenate([np.stack([a, b, c], 1), np.stack([a, c, d], 1)])
    return _grids[key]


def _triangles(obs):
    """(points, triangles wound as the geometric normal du x dv, surface of each triangle) of the displays, world space; of many surfaces
    coarser ones where they are not trimmed."""
    from . import SPARSE_KEY, TESS_STEPS, display_child, rebuild_display
    from .importing import TRIM_KEY
    from .visual import OPPOSITE
    pts, tris, own, n, ds = [], [], [], 0, []
    for o in obs:
        d = display_child(o)
        if d is None or d.type != 'MESH' or not len(d.data.polygons):
            rebuild_display(o)
            d = display_child(o)
        ds.append(d.data)
    many = sum(len(me.vertices) for me in ds)
    step = 1 if many < 200_000 else 2 if many < 800_000 else 4
    for i, (o, me) in enumerate(zip(obs, ds)):
        P = np.empty(3 * len(me.vertices), np.float32)
        me.vertices.foreach_get("co", P)
        P = P.reshape(-1, 3)
        nu, nv = tuple(me.get(SPARSE_KEY, ())) or (TESS_STEPS, TESS_STEPS)
        if TRIM_KEY not in o and (nu + 1) * (nv + 1) == len(P):
            at, T = _grid(nu, nv, step)
            P = P[at]
        else:
            me.calc_loop_triangles()
            T = np.empty(3 * len(me.loop_triangles), np.int32)
            me.loop_triangles.foreach_get("vertices", T)
            T = T.reshape(-1, 3)
            if me.get(OPPOSITE):
                T = T[:, ::-1]
        M = np.array(o.matrix_world)
        pts.append(P.astype(np.float64) @ M[:3, :3].T + M[:3, 3])
        tris.append(T.astype(np.int64) + n)
        own.append(np.full(len(T), i))
        n += len(pts[-1])
    return np.concatenate(pts), np.concatenate(tris), np.concatenate(own)


def _bytes(a, kind="<f8"):
    return np.ascontiguousarray(a).astype(kind).tobytes()


def analyse(obs, mm):
    """mm: millimetres per scene unit."""
    from . import sc
    from .visual import opposite
    n = len(obs)
    P, T, own = _triangles(obs)
    middle = 0.5 * (P.min(axis=0) + P.max(axis=0))
    P = P - middle
    size = float(np.linalg.norm(np.ptp(P, axis=0))) or 1.0
    near = NEAR_MM / mm
    meets, rims = _meets(obs, near, max(near, min(GAP_MM / mm, 0.03 * size)))

    A, B, C = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
    N = np.cross(B - A, C - A)
    area = np.linalg.norm(N, axis=1)
    N = N / np.maximum(area, 1e-300)[:, None]
    mid = (A + B + C) / 3.0
    ends, rng = np.cumsum(np.bincount(own, minlength=n)), np.random.default_rng(1)

    def of(faces):
        """The triangles of some surfaces, and `sample(k)`: k of them evenly over the area (numbers in the first list)."""
        ids = np.concatenate([np.arange(ends[i - 1] if i else 0, ends[i]) for i in faces])
        w = np.cumsum(area[ids])
        return ids, lambda k: np.searchsorted(w, (np.arange(k) + rng.random(k)) / k * w[-1]).clip(0, len(ids) - 1)

    def groups(number):
        out = {}
        for i, r in enumerate(number):
            out.setdefault(r, []).append(i)
        return out

    # ---- common edges of two surfaces, the best first
    signs, whole, sure, rest, late = _Signs(n + 1), _Signs(n), [], [], []         # (number n: the outside)
    for a, b, _gap, against, along, alike, opposed, opened, lone, wide in meets:
        if wide:
            continue
        whole.join(a, b, False)
        rim, length = max(min(rims[a][0], rims[b][0]), 1e-300), against + along
        clear = abs(against - along) / length
        c = (clear * (0.05 + opened) * min(1.0, 20.0 * length / rim), a, b, along > against, clear)
        if alike + opposed > 0.5 * rim:                   # one surface on the other
            rest.append((-1.0, a, b, opposed > alike, 0.0))
        elif opened < 0.1 and length < 0.15 * rim:        # they overlap for a short way, like shingles: the same side, if nothing better is known
            late.append((*c[:3], along <= against, clear))
        elif opened < 0.25 and length < 0.05 * rim:       # a short touch, folded back: says less than a long edge beside a gap
            late.append(c)
        else:
            (sure if lone > 0.5 * length and clear > 0.5 else rest).append(c)
    sure.sort(key=lambda t: (-t[0], t[1], t[2]))
    for _w, a, b, differ, _c in sure:
        signs.join(a, b, differ)

    # ---- edges where more than two meet: bodies that touch each other, or a rib on a sheet. What closes a body is told by counting
    together = [whole.root(i)[0] for i in range(n)]
    sets, inner = len(set(together)), set()
    if rest:
        now = [signs.root(i) for i in range(n)]
        busy = {together[a] for _w, a, _b, _d, _c in rest}
        for r, faces in groups(together).items():
            if r not in busy:
                continue
            all_, _s = of(faces)
            corner = np.arange(3 * len(all_)).reshape(-1, 3)
            at, sign, start, some = [], [], [0], list(groups([now[i][0] for i in faces]).values())
            for g in some:
                ids, sample = of([faces[x] for x in g])
                at.append(ids[sample(max(9, min(48, 20000 // len(some))))])
                sign.append(np.array([-1.0 if now[own[t]][1] else 1.0 for t in at[-1]]))
                start.append(start[-1] + len(at[-1]))
            at, sign = np.concatenate(at), np.concatenate(sign)
            got = np.frombuffer(sc.ray_parity(_bytes(P[T[all_]].reshape(-1, 3)), _bytes(corner, "<u4"), _bytes(mid[at]), _bytes(N[at] * sign[:, None]),
                                              9, 1e-6 * size), "<f8").reshape(-1, 2)
            for g, s0, s1 in zip(some, start[:-1], start[1:]):
                first, one = now[faces[g[0]]][0], got[s0:s1][got[s0:s1, 1] < 0.5, 0]       # (where not both sides are inside)
                if len(one) > 2 and abs(one.mean()) > 0.6:
                    signs.join(n, first, one.mean() < 0.0)
                if len(one) < 0.5 * (s1 - s0):
                    inner.add(first)
        rest = [(w, a, b, not differ, c) if w < 0.0 and (now[a][0] in inner or now[b][0] in inner) else (w, a, b, differ, c) for w, a, b, differ, c in rest]
        rest.sort(key=lambda t: (t[0] >= 0.0, -t[0], t[1], t[2]))        # (two bodies' faces on each other: away from each other)
        for _w, a, b, differ, _c in rest:
            signs.join(a, b, differ)
        # ---- one surface on another: which one belongs to which body the edges do not tell. Turned rightly, bodies have a whole winding number everywhere
        pairs = {}
        for w, a, b, _d, _c in rest:
            if w < 0.0:
                pairs.setdefault(together[a], []).append((a, b))
        beside = {}
        for m in meets if pairs else ():
            if not m[-1]:
                beside.setdefault(m[0], set()).add(m[1])
                beside.setdefault(m[1], set()).add(m[0])
        for r, faces in groups(together).items():
            if r in pairs:
                doubled = {i for p in pairs[r] for i in p}
                runs = [[faces[x] for x in f] for f in groups([now[i][0] for i in faces]).values() if 1 < len(f) <= 50]
                runs = [f for f in runs if doubled.intersection(f)]
                twin = {}
                for x, y in pairs[r]:
                    twin.setdefault(x, set()).add(y)
                    twin.setdefault(y, set()).add(x)
                runs += [f for f in ([i for i in f if i not in doubled] for f in runs) if f] + [sorted(set(f).union(*(twin.get(i, ()) for i in f))) for f in runs]
                doubled = sorted(doubled.union(*runs))
                asked = sorted(set(doubled).union(*(beside[i] for i in doubled)))
                all_, _s = of(faces)
                if 10 * len(asked) * len(all_) > 4e9:      # (some seconds)
                    continue
                at = np.concatenate([ids[sample(5)] for ids, sample in map(of, ([i] for i in asked))])
                sign = np.array([-1.0 if signs.root(i)[1] else 1.0 for i in range(n)])
                column = np.full(n, len(doubled))
                column[doubled] = np.arange(len(doubled))
                X = T[all_]
                X = np.where(sign[own[all_]][:, None] < 0.0, X[:, ::-1], X)
                lift = 1e-6 * size * N[at] * sign[own[at]][:, None]
                W = np.frombuffer(sc.turning_shares(_bytes(P[X].reshape(-1, 3)), _bytes(np.arange(3 * len(X)), "<u4"), _bytes(column[own[all_]], "<u4"),
                                                    len(doubled) + 1, _bytes(np.r_[mid[at] + lift, mid[at] - lift])), "<f8").reshape(2 * len(at), -1)
                for i in _whole(W, [[column[i]] for i in doubled] + [column[list(f)].tolist() for f in (*pairs[r], *runs)]):
                    signs.turned[doubled[i]] = not signs.turned[doubled[i]]
    first = [signs.root(i) for i in range(n)]

    # ---- free edges beside each other: votes between two sets, by how smoothly the surfaces go on into each other
    free, votes = {}, {}
    for (r, _p), rim in zip(first, rims):
        free[r] = free.get(r, 0.0) + rim[1]
    for a, b, _gap, against, along, _alike, _opposed, opened, _lone, wide in meets:
        (ra, pa), (rb, pb) = first[a], first[b]
        if wide and ra != rb:
            if ra > rb:
                ra, pa, rb, pb = rb, pb, ra, pa
            s = opened * (against - along) * (-1.0 if pa ^ pb else 1.0)
            v = votes.setdefault((ra, rb), [0.0, 0.0])
            v[0] += s
            v[1] += opened * (against + along)
    for (a, b), (s, total) in sorted(votes.items(), key=lambda v: (-abs(v[1][0]), v[0])):
        if abs(s) > 0.6 * total and abs(s) > 0.05 * min(free[a], free[b]):
            signs.join(a, b, s < 0.0)
    for _w, a, b, differ, _c in sorted(late, key=lambda t: (-t[0], t[1], t[2])):
        signs.join(a, b, differ)

    # ---- places that do not agree: along an edge the boundaries cancel out where every body or sheet goes on, however many meet there (sets told
    # by counting: their sides are sure, bodies that touch along a part of an edge are no contradiction)
    open_, wrong = np.array([rim[0] - rim[1] for rim in rims]), []
    for a, b, _gap, against, along, _alike, _opposed, _open, _lone, wide in meets:
        if not wide:
            s = (against - along) * (-1.0 if signs.root(a)[1] ^ signs.root(b)[1] else 1.0)
            open_[[a, b]] -= s
            if s < -0.5 * (against + along):
                wrong.append((a, b, against + along))
    on = {(a, b) for w, a, b, _d, _c in rest if w < 0.0} | {(a, b) for _w, a, b, _d, _c in late}
    conflicts = [(a, b) for a, b, length in wrong if (a, b) not in on and signs.root(a)[0] != signs.root(n)[0] and max(abs(open_[a]), abs(open_[b])) > 0.5 * length]

    # ---- samples on every set, with the normal the set agrees on
    root = np.array([signs.root(i)[0] for i in range(n)])
    odd = np.array([signs.root(i)[1] for i in range(n)])
    N = N * np.where(odd[own], -1.0, 1.0)[:, None]
    T = np.where(odd[own][:, None], T[:, ::-1], T)
    out, against = signs.root(n)
    parts, those = [], groups(root.tolist())
    share = max(24, min(POINTS, int(40000 / len(those))))
    for r, faces in those.items():
        ids, sample = of(faces)
        if not len(ids):
            continue
        k = max(24, min(share, int(4e8 / len(ids))))
        at = sample(k)
        if r == out:                                      # (told by counting)
            parts.append({"root": r, "at": ids[at], "sure": True, "side": -1 if against else 1})
            continue
        corner = np.arange(3 * len(ids)).reshape(-1, 3)
        W = 2.0 * np.frombuffer(sc.turning(_bytes(P[T[ids]].reshape(-1, 3)), _bytes(corner, "<u4"), _bytes(mid[ids[at]]), _bytes(at, "<u4")), "<f8")
        parts.append({"root": r, "at": ids[at], "bend": float(W.mean()), "error": float(W.std()) / k ** 0.5, "sure": False, "side": 0})
    # ---- which side is the outside
    look = []
    for p in parts:
        if p["side"]:
            continue
        if abs(p["bend"]) >= CLOSED:
            p["side"], p["sure"] = (1 if p["bend"] > 0.0 else -1), True
        else:
            look.append(p)
    if look:
        ids = np.concatenate([p["at"] for p in look])
        both = np.frombuffer(sc.open_share(_bytes(P), _bytes(T, "<u4"), _bytes(np.r_[mid[ids], mid[ids]]), _bytes(np.r_[N[ids], -N[ids]]),
                                           DIRECTIONS, 1e-5 * size), "<f8").reshape(2, -1)
        k = 0
        for p in look:
            up, down = both[:, k:k + len(p["at"])].mean(axis=1)
            k += len(p["at"])
            seen = (up - down) / max(up + down, 1e-300) if max(up, down) > 0.01 else 0.0
            if abs(seen) >= SEEN:
                p["side"] = 1 if seen > 0.0 else -1
                p["sure"] = p["bend"] * seen >= 0.0 or abs(p["bend"]) < BULGE or abs(seen) >= 0.25
            elif abs(p["bend"]) >= BULGE and abs(p["bend"]) > 3.0 * p["error"]:
                p["side"], p["sure"] = (1 if p["bend"] > 0.0 else -1), True
    # ---- flat ones by what lies beside them
    known = [p for p in parts if p["side"]]
    if known and len(known) < len(parts):
        K = np.concatenate([p["at"] for p in known])
        KN = N[K] * np.concatenate([np.full(len(p["at"]), p["side"]) for p in known])[:, None]
        for p in parts:
            if p["side"]:
                continue
            vote = 0
            for i in p["at"]:
                d = np.linalg.norm(mid[K] - mid[i], axis=1)
                c = KN @ N[i]
                d[np.abs(c) < 0.8] = np.inf
                j = int(np.argmin(d))
                vote += 0 if d[j] > 0.1 * size else 1 if c[j] > 0.0 else -1
            if abs(vote) > 0.5 * len(p["at"]):
                p["side"], p["sure"] = (1 if vote > 0 else -1), True
    side = {}
    shown = np.array([-1.0 if opposite(o) else 1.0 for o in obs]) * np.where(odd, -1.0, 1.0)
    lay = np.bincount(own, weights=area, minlength=n)
    doubtful = {p["root"] for p in parts if not p["sure"]}
    for p in parts:
        r = p["root"]
        side[r] = p["side"] or (1 if float((shown * lay)[root == r].sum()) >= 0.0 else -1)
    unclear = len({together[i] for i in range(n) if int(root[i]) in doubtful})
    turn = [bool(odd[i]) != (side.get(int(root[i]), 1) < 0) for i in range(n)]
    return Result(turn, sets, unclear, [(obs[a].name, obs[b].name) for a, b in conflicts])


# --------------------------------------------------------------------------- history

OWN_KEYS = ("sc_rig", "sc_refs", "sc_settled", "sc_subdiv_made", "sc_mirror_of", "sc_transformer", "sc_lattice")
PLAIN = {"sc_surface", "sc_cv", "sc_trim", "sc_trim_stages", "sc_shell", "sc_own_name", "sc_symm_of", "sc_display", "sc_report", "sc_comment"}


def with_history(obs):
    """Which of the surfaces a tool built, or something else is built from or bound to: {name: the names of the objects that refer to it}."""
    import re

    from .menutools import HISTORY_KEYS, history_found
    names, users, on = {o.name for o in obs}, {}, {}
    words = re.compile(r'"((?:[^"\\]|\\.)*)"')
    for o in bpy.data.objects:
        if "sc_display" in o:
            continue
        for key in o.keys():
            if not key.startswith(("sc_", "surfcore_")) or key in PLAIN:
                continue
            v = o[key]
            if not isinstance(v, str):
                continue
            if key == "sc_cos":                           # a curve on the surface goes along; what is built from it does not
                try:
                    on[o.name] = json.loads(v).get("surface")
                except (ValueError, AttributeError):
                    pass
                continue
            found = {v}
            if v[:1] in ("{", "["):
                found = set(words.findall(v))
                if "\\" in v:                             # (JSON writes other letters as \\uXXXX)
                    found |= {json.loads(f'"{w}"') for w in found if "\\" in w}
            for w in found:
                users.setdefault(w, set()).add(o.name)
    out = {}
    for o in obs:
        if any(k in o for k in (*HISTORY_KEYS, *OWN_KEYS)) or history_found(o) or users.get(o.name, set()) - {o.name}:
            out[o.name] = users.get(o.name, set()) - {o.name}
    for c, s in on.items():
        if s in names and users.get(c, set()) - {c}:
            out.setdefault(s, set()).update(users[c] - {c})
    return out


# --------------------------------------------------------------------------- turning round

KNOWN = {"position", "custom_normal", ".edge_verts", ".corner_vert", ".corner_edge", "sharp_face", ".select_vert", ".select_edge", ".select_poly"}


def _turn_display(ob, u01):
    """The display mesh of a surface whose U was just reversed (its flag cleared): the same points, wound the other way round, instead of a new
    one. False when it carries something else and has to be made again."""
    from . import SPARSE_KEY, TESS_STEPS, curveval, display_child, sign_display
    from .importing import TRIM_KEY
    from .visual import OPPOSITE, _mark, put_normals
    d = display_child(ob)
    me = d.data if d is not None and d.type == 'MESH' else None
    if me is None or me.users > 1 or "sc_occlusion" in ob or not {a.name for a in me.attributes} <= KNOWN | {curveval.UV_ATTR}:
        return False
    n = len(me.vertices)
    a, uv = me.attributes.get("custom_normal"), me.attributes.get(curveval.UV_ATTR)
    if a is None or uv is None or len(a.data) != n or len(uv.data) != n:
        return False
    N, was = np.empty(3 * n, np.float32), bool(me.get(OPPOSITE))
    a.data.foreach_get("vector", N)
    N = N.reshape(-1, 3) * (1.0 if was else -1.0)         # the new geometric normals
    if TRIM_KEY in ob:
        if not was:
            me.flip_normals()
        _mark(me, False)
        q = np.empty(2 * n, np.float32)
        uv.data.foreach_get("vector", q)
        q[::2] = u01 - q[::2]
        uv.data.foreach_set("vector", q)
    else:                                                 # a grid: its points stand in the order of U, whoever builds it next
        nu, nv = tuple(me.get(SPARSE_KEY, ())) or (TESS_STEPS, TESS_STEPS)
        if (nu + 1) * (nv + 1) != n:
            return False
        P = np.empty(3 * n, np.float32)
        me.vertices.foreach_get("co", P)
        me.vertices.foreach_set("co", np.ascontiguousarray(P.reshape(nu + 1, nv + 1, 3)[::-1]).reshape(-1))
        N = np.ascontiguousarray(N.reshape(nu + 1, nv + 1, 3)[::-1]).reshape(-1, 3)
    put_normals(ob, d, N)
    me.update()
    sign_display(ob, me)
    d.update_tag()
    curveval.refresh_object(ob)
    return True


def turn_all(obs):
    """Reverse U of many surfaces that have no history (surfedit.turn_geometry for one): trims, trim stages, curves on them and picked edges
    follow; they are shown from their geometric side."""
    from . import rebuild_display, surface_tuple
    from .degree_ui import write_surface
    from .edges import picked, set_picked
    from .importing import TRIM_KEY
    from .surfedit import COS_KEY, STAGES_KEY, domain, reverse_u
    from .visual import OPPOSITE
    names, on = {o.name: o for o in obs}, {}
    for c in bpy.data.objects:
        if COS_KEY in c:
            try:
                d = json.loads(c[COS_KEY])
            except ValueError:
                continue
            if d.get("surface") in names and d.get("uv"):
                on.setdefault(d["surface"], []).append((c, d))
    for ob in obs:
        S = surface_tuple(ob)
        (u0, u1), _v = domain(S)
        s = u0 + u1

        def conv(text):
            return text and json.dumps({"loops": [[[s - p[0], *p[1:]] for p in lp] for lp in json.loads(text)["loops"]]})
        if ob.get(TRIM_KEY):
            ob[TRIM_KEY] = conv(ob[TRIM_KEY])
        if ob.get(STAGES_KEY):
            ob[STAGES_KEY] = json.dumps([conv(t) for t in json.loads(ob[STAGES_KEY])])
        for c, d in on.get(ob.name, ()):
            d["uv"] = [[s - p[0], *p[1:]] for p in d["uv"]]
            c[COS_KEY] = json.dumps(d)
        write_surface(ob, reverse_u(S))
        if OPPOSITE in ob:
            del ob[OPPOSITE]
        if not _turn_display(ob, s):
            rebuild_display(ob)
    scene = bpy.context.scene
    edges = picked(scene)
    if any(n in names for n, *_r in edges):               # (an edge of a trim is known by its marks: those are not turned, it is unpicked)
        other = {"U0": "U1", "U1": "U0"}
        set_picked(scene, [(e[0], other.get(e[1], e[1]), *e[2:]) if e[0] in names else e for e in edges if e[0] not in names or e[1][:1] in "UV"])


# --------------------------------------------------------------------------- the operator

def _state(obs):
    """What the surfaces are now: {name: number}."""
    from . import cage_array
    from .visual import opposite
    return {o.name: hashlib.blake2b(b"".join((cage_array(o).tobytes(), np.array(o.matrix_world).tobytes(), str(o.get("sc_trim", "")).encode(),
                                              b"%d" % opposite(o))), digest_size=8).digest() for o in obs}


def _result(obs, state, mm):
    """(per surface whether to turn it, Result); kept for the re-runs of the options window, which undo to the same state."""
    key = (mm, tuple(sorted(state.items())))
    if _cache["key"] != key:
        r = analyse(obs, mm)
        _cache["key"], _cache["result"] = key, ({o.name: t for o, t in zip(obs, r.turn)}, r)
    turn, r = _cache["result"]
    return [turn[o.name] for o in obs], r


def _some(n, what):
    return f"{n} {what}{'' if n == 1 else 's'}"


class SURFCORE_OT_unify_object(bpy.types.Operator):
    """Unify Object Normals: click one surface; all surfaces of its object (its group, else everything joined to it along edges) are turned to
    face the same way, outside. Start it again on the same object to turn everything to the other side"""
    bl_idname = "surfcore.unify_object"
    bl_label = "Unify Object Normals"
    bl_options = {'REGISTER', 'UNDO'}
    flip_all: BoolProperty(name="Flip All", default=False, options={'SKIP_SAVE'}, description="Turn the whole object to the other side")
    unify_type: EnumProperty(name="Unify Type", default="BOTH", items=[
        ("VISUAL", "Visual", "Only the side that is shown: CVs, U and V stay; offsets and exported files keep their direction"),
        ("BOTH", "Visual And Geometric", "The surfaces themselves are turned (U reversed), so that offsets and exported files follow")])
    delete_history: BoolProperty(name="Delete History", default=False, options={'SKIP_SAVE'},
                                 description="Surfaces with construction history, or that others are built from, lose it and are turned too; "
                                             "off: they keep it, and only the side that is shown is turned")
    show_sides: BoolProperty(name="Show Sides", default=True,
                             description="Shade the object blue on its front and yellow on its back until something else is picked or another tool starts")
    sc_turn: StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})        # what this run is, for its re-runs: AUTO, OTHER (started again)

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def draw(self, context):
        col = self.layout.column()
        col.use_property_split = True
        col.prop(self, "flip_all")
        col.prop(self, "unify_type", expand=True)
        if self.unify_type == "BOTH":
            col.prop(self, "delete_history")
        col.prop(self, "show_sides")

    def execute(self, context):
        from . import mm_per_unit
        from .surfedit import picked_surfaces
        from .visual import opposite, set_opposite
        obs = members(context, picked_surfaces(context))
        if not obs:
            self.report({'INFO'}, "Unify Object Normals: click a surface of the object")
            return {'CANCELLED'}
        state = _state(obs)
        if not self.sc_turn:
            self.sc_turn = "OTHER" if state == _last["state"] else "AUTO"
        r = None
        if self.sc_turn == "OTHER":                       # as they are they agree: each against its side now
            turn = [opposite(o) == self.flip_all for o in obs]
        else:
            turn, r = _result(obs, state, mm_per_unit(context.scene))
            turn = [t != self.flip_all for t in turn]
        was = [opposite(o) for o in obs]
        both = self.unify_type == "BOTH"
        kept = with_history([o for o, t in zip(obs, turn) if t]) if both else {}
        lost = 0
        if kept and self.delete_history:
            from .menutools import delete_history
            gone = {n for name, users in kept.items() for n in (name, *users)}
            lost = len(delete_history([o for o in map(bpy.data.objects.get, sorted(gone)) if o is not None and o.library is None]))
            kept = with_history([o for o, t in zip(obs, turn) if t])
        geo = [o for o, t in zip(obs, turn) if t and both and o.name not in kept]
        done = set(geo)
        turn_all(geo)
        for o, t in zip(obs, turn):
            if o not in done:
                set_opposite(o, t)
        # (the side seen now is against the one before: turned geometry, or the flag, not both)
        n = sum((o in done) != (w != opposite(o)) for o, w in zip(obs, was))
        _last["state"] = _state(obs)
        self._pick(context, obs)
        if self.show_sides:
            show(context, obs)
        self._tell(obs, r, n, len(geo), len(kept), lost)
        return {'FINISHED'}

    def _pick(self, context, obs):
        from . import display_child, remember_selection
        want = set(obs)
        for o in list(context.selected_objects):
            if o not in want:
                o.select_set(False)
        for o in obs:
            for x in (o, display_child(o)):
                if x is not None:
                    x.select_set(True)
        if context.view_layer.objects.active not in want:
            context.view_layer.objects.active = obs[0]
        remember_selection(context.view_layer)

    def _tell(self, obs, r, n, geo, kept, lost):
        text = [f"{_some(len(obs), 'surface')}, {n} turned round"]
        if r is None:
            text = [f"{_some(len(obs), 'surface')}, all {'as before' if self.flip_all else 'turned to the other side'}"]
        else:
            text[0] = f"{_some(len(obs), 'surface')} in {_some(r.sets, 'connected set')}, {n} turned round"
        if kept:
            text.append(f"{kept} with history only shown from the other side (Delete History turns their geometry too)")
        if lost:
            text.append(f"history deleted on {_some(lost, 'object')}")
        warn = False
        if r is not None and r.unclear:
            text.append(f"no clear outer side for {_some(r.unclear, 'set')} (check: Flip All turns everything)")
            warn = True
        if r is not None and r.conflicts:
            a, b = r.conflicts[0]
            text.append(f"{_some(len(r.conflicts), 'place')} where surfaces touch and cannot agree (first: {a} and {b})")
            warn = True
        self.report({'WARNING' if warn else 'INFO'}, "Unify Object Normals: " + "; ".join(text))


# --------------------------------------------------------------------------- the sides shown

_shown = {"names": None, "session": None}


def show(context, obs):
    """The object in the orientation tools' colours until something else is picked, a tool starts or the picks are undone."""
    from . import orient, prompts
    if bpy.app.background:
        return
    orient.shade_objects(context, "VISUAL", obs)
    _shown["names"], _shown["session"] = {o.name for o in obs}, prompts._session["id"]
    if not bpy.app.timers.is_registered(_watch):
        bpy.app.timers.register(_watch, first_interval=0.2)
    prompts._redraw_views(context)


def hide():
    from . import orient, prompts
    if _shown["names"] is not None:
        _shown["names"] = None
        orient.shade_off()
        prompts._redraw_views(bpy.context)


def _watch():
    from . import is_surface, prompts
    if _shown["names"] is None:
        return None
    c = bpy.context
    try:
        now = {o.name for o in c.view_layer.objects.selected if is_surface(o) and not o.get("sc_display")}
        if c.mode == 'OBJECT' and prompts._session["id"] == _shown["session"] and now == _shown["names"]:
            return 0.2
    except (AttributeError, ReferenceError):
        pass
    hide()
    return None


@bpy.app.handlers.persistent
def _on_load(*_):
    _shown["names"] = _last["state"] = _cache["key"] = _cache["result"] = None


def register():
    from .prompts import prepare
    bpy.utils.register_class(prepare(SURFCORE_OT_unify_object))
    bpy.app.handlers.load_post.append(_on_load)


def unregister():
    if _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    if bpy.app.timers.is_registered(_watch):
        bpy.app.timers.unregister(_watch)
    _shown["names"] = None
    bpy.utils.unregister_class(SURFCORE_OT_unify_object)
