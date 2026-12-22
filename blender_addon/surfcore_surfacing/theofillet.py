# SPDX-License-Identifier: GPL-3.0-or-later
"""Surface Fillet, Construction Type Build Theoretical, as Alias 2027.1 builds it (alias_check/FILLET_THEO_2027.md).

The fillet's contacts are measured from the theoretical edge: the intersection of the two surfaces (extended when
they only meet at an edge). At every station along it, in the plane square to the intersection, each contact lies
on its surface at the same straight distance d from the intersection point: Tangent Length: d = the length; Chordal
Length: d such that the two contacts are the length apart. Between the contacts the section of the Section Type is
drawn in the frame of the two tangent lines (the surfaces' directions in that plane at the contacts), as Arc (Chord)
does. On planar faces this is Arc (Chord) exactly (both measure from the same corner); on curved faces Arc measures
from the tangent lines' corner, Build Theoretical from the surfaces' own intersection.
"""

import math

import numpy as np

SECTIONS = {"G1_TANGENT": "G1_TANGENT_ARC", "G1_CIRCULAR": "G1_CIRCULAR_ARC"}   # the shapes Arc (Chord) draws


def _extended(sc, S, reach):
    from .surfedit import closed_directions
    closed = closed_directions(sc, S)           # a pipe is not carried on over its seam
    for e in ("U0", "U1", "V0", "V1"):
        if closed[0 if e[0] == "U" else 1]:
            continue
        try:
            S = sc.surface_extend(S, e, reach)
        except ValueError:
            pass
    return S


def _point_normal(sc, S, u, v):
    p, n = sc.surface_eval(S, [(float(u), float(v))])
    return np.array(p[0], dtype=np.float64), np.array(n[0], dtype=np.float64)


def _on_both(sc, A, B, q, tol):
    """The intersection point of A and B nearest q (alternating projections)."""
    q = np.asarray(q, dtype=np.float64)
    for _ in range(200):
        ua, va, _d = sc.surface_closest(A, tuple(map(float, q)))
        pa = _point_normal(sc, A, ua, va)[0]
        ub, vb, _d = sc.surface_closest(B, tuple(map(float, pa)))
        pb = _point_normal(sc, B, ub, vb)[0]
        step = float(np.linalg.norm(pb - q))
        q = pb
        if step < tol and float(np.linalg.norm(pa - pb)) < tol:
            break
    return q


def _seam_ends(uv, dom, closed):
    """The contact line's end points on the side of the seam the line comes from (closed surfaces)."""
    uv = [list(q) for q in uv]
    for e, i in ((0, 1), (-1, -2)):
        for c in (0, 1):
            a, b = dom[c]
            if closed[c] and abs(uv[e][c] - uv[i][c]) > 0.5 * (b - a):
                uv[e][c] = a if uv[i][c] - a < b - uv[i][c] else b
    return [tuple(q) for q in uv]


def _contact(sc, S, K, T, d, guess_dir, tol, closed=(False, False)):
    """The point of S in the plane through K square to T at the straight distance d from K, near K + d guess_dir:
    (point, (u, v))."""
    u, v, _d = sc.surface_closest(S, tuple(map(float, K + d * guess_dir)))
    for _ in range(40):
        D = sc.surface_derivs(S, float(u), float(v), 1)
        X = np.array(D[0][0], dtype=np.float64)
        Xu, Xv = np.array(D[1][0], dtype=np.float64), np.array(D[0][1], dtype=np.float64)
        r = X - K
        dist = float(np.linalg.norm(r))
        f = np.array([float(T @ r), dist - d])
        if abs(f[0]) < tol and abs(f[1]) < tol:
            break
        J = np.array([[T @ Xu, T @ Xv], [r @ Xu / max(dist, 1e-300), r @ Xv / max(dist, 1e-300)]])
        try:
            du_, dv_ = np.linalg.solve(J, -f)
        except np.linalg.LinAlgError:
            break
        u, v = u + du_, v + dv_
        if closed[0]:                           # round the pipe, over its seam
            a, b = S[2][S[0]], S[2][-S[0] - 1]
            u = a + (u - a) % (b - a)
        if closed[1]:
            a, b = S[3][S[1]], S[3][-S[1] - 1]
            v = a + (v - a) % (b - a)
    return _point_normal(sc, S, u, v)[0], (float(u), float(v))


def _tangent_toward(n, T, toward):
    t = np.cross(T, n)
    t /= max(np.linalg.norm(t), 1e-300)
    return t if float(t @ toward) >= 0.0 else -t


def fillet_theoretical(sc, A, B, spec, sa, sb, ends=None):
    """Build Theoretical between surfaces A and B (world SurfT), ball sides sa / sb (the normals times them point
    into the corner the fillet fills). spec: "theoretical" ("TANGENT" / "CHORD"), "radius" (the length), "section",
    "form". ends: Flow Control and the trims (filletflow.core_args): the fillet runs on over the longer surfaces and is cut
    there; without them it ends where one surface does. Returns (fillet SurfT with U across and V along, contact uv on A,
    contact uv on B)."""
    from .fflange import _fit_tracks, halving_spans, _tol
    from .surfedit import closed_directions
    mode = spec.get("theoretical", "CHORD")
    length = float(spec["radius"])
    # Variable: the length runs through the points (0, Start) .. (1, End) along the fillet, as the variable radius does
    # (filletradius.radius_law); the positions count between the fillet's ends, found again once the lengths are set
    pts = None
    if spec.get("end_radius"):
        from .filletradius import radius_law
        pts = sorted([(0.0, length)] + [(float(t), float(r)) for t, r in spec.get("mids", [])] +
                     [(1.0, float(spec["end_radius"]))])
        if not all(r > 0.0 for _t, r in pts):
            raise ValueError("the length must be positive")
        length = max(r for _t, r in pts)
    frame = [0.0, 1.0]

    def length_at(s):
        if pts is None:
            return length
        return radius_law(pts, (s - frame[0]) / max(frame[1] - frame[0], 1e-300))
    section = spec.get("section", "G1_TANGENT")
    form = float(spec.get("form", 0.5))
    if section not in SECTIONS:
        raise ValueError("Build Theoretical is built for the G1 Tangent and G1 Circular sections")
    if not length > 0.0:
        raise ValueError("the length must be positive")
    size = float(np.linalg.norm(np.ptp(np.array(A[6]), axis=0)) + np.linalg.norm(np.ptp(np.array(B[6]), axis=0)))
    tol = 1e-9 * (1.0 + size)
    reach = 4.0 * length
    # (flat surfaces are carried on as far as the longer one goes: Alias' Extend; curved ones by four lengths)
    Ae, Be = (_extended(sc, S, max(reach, size) if ends and (S[0], S[1]) == (1, 1) else reach) for S in (A, B))
    chains = sc.intersect_surfaces(Ae, Be, 60)
    if not chains:
        raise ValueError("the surfaces do not meet: there is no theoretical edge")
    chain = max(chains, key=len)
    P = np.array([c[0] for c in chain], dtype=np.float64)
    sl = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    Ltot = float(sl[-1])
    ca_, cb_ = closed_directions(sc, A), closed_directions(sc, B)
    dom = [((S[2][S[0]], S[2][-S[0] - 1]), (S[3][S[1]], S[3][-S[1] - 1])) for S in (A, B)]
    ring = len(P) > 8 and float(np.linalg.norm(P[0] - P[-1])) < 1e-6 * Ltot     # round a pipe: no ends

    def turn(k):                                # the ring started at its point k
        nonlocal P, sl
        P = np.vstack([P[k:-1], P[:k + 1]])
        sl = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    if ring:                                    # on the seam of a surface it runs round
        for i, cl, dm in ((1, ca_, dom[0]), (2, cb_, dom[1])):
            x = [np.array([(c[i][q] - dm[q][0]) / (dm[q][1] - dm[q][0]) for c in chain]) for q in (0, 1) if cl[q]]
            hits = [(min(y[k], 1 - y[k], y[k + 1], 1 - y[k + 1]), k if min(y[k], 1 - y[k]) <= min(y[k + 1], 1 - y[k + 1]) else k + 1)
                    for y in x for k in range(len(y) - 1) if abs(y[k] - y[k + 1]) > 0.5]
            if hits:
                turn(min(hits)[1] % (len(P) - 1))
                break
    if Ltot <= 0.0:
        raise ValueError("the theoretical edge has no length")
    frame[:] = [0.0, Ltot]
    span_dir = (P[-1] - P[0]) / max(np.linalg.norm(P[-1] - P[0]), 1e-300)

    def station(s):
        """At arc length s along the theoretical edge: (section CVs from the A contact to the B contact, A contact
        and its uv, B contact and its uv, inside both originals)."""
        q = np.array([np.interp(s, sl, P[:, i]) for i in range(3)])
        K = _on_both(sc, Ae, Be, q, tol)
        ua, va, _d = sc.surface_closest(Ae, tuple(map(float, K)))
        ub, vb, _d = sc.surface_closest(Be, tuple(map(float, K)))
        na = _point_normal(sc, Ae, ua, va)[1] * sa
        nb = _point_normal(sc, Be, ub, vb)[1] * sb
        T = np.cross(na, nb)
        T /= max(np.linalg.norm(T), 1e-300)
        if ring:
            h = 1e-3 * Ltot
            along = [np.array([np.interp(x % Ltot, sl, P[:, i]) for i in range(3)]) for x in (s - h, s + h)]
            if float(T @ (along[1] - along[0])) < 0.0:
                T = -T
        elif float(T @ span_dir) < 0.0:
            T = -T
        ta, tb = _tangent_toward(na, T, nb), _tangent_toward(nb, T, na)   # A's contact on B's ball side, and back

        def contacts(d):
            ca, uva = _contact(sc, Ae, K, T, d, ta, tol, ca_)
            cb, uvb = _contact(sc, Be, K, T, d, tb, tol, cb_)
            return ca, uva, cb, uvb
        L = length_at(s)
        if mode == "TANGENT":
            d = L
        else:                                   # Chordal Length: the contacts that far apart, equally far from K
            phi = math.acos(float(np.clip(ta @ tb, -1.0, 1.0)))
            d0 = L / max(2.0 * math.sin(0.5 * phi), 1e-6)
            g = lambda x: float(np.linalg.norm(contacts(x)[0] - contacts(x)[2])) - L
            d1 = d0 * 1.01
            g0, g1 = g(d0), g(d1)
            for _ in range(30):
                if abs(g1) < tol or abs(g1 - g0) < 1e-300:
                    break
                d0, d1, g0 = d1, d1 - g1 * (d1 - d0) / (g1 - g0), g1
                g1 = g(d1)
            d = d1
        ca, uva, cb, uvb = contacts(d)
        tan_a = _tangent_toward(_point_normal(sc, Ae, *uva)[1], T, K - ca)
        tan_b = _tangent_toward(_point_normal(sc, Be, *uvb)[1], T, K - cb)
        # the tangent lines' corner (least squares: they lie in one plane up to the surfaces' twist)
        M = np.column_stack([tan_a, -tan_b])
        (al, be), *_ = np.linalg.lstsq(M, cb - ca, rcond=None)
        Kt = 0.5 * ((ca + al * tan_a) + (cb + be * tan_b))
        la, lb = ca - Kt, cb - Kt
        theta = math.acos(float(np.clip((la @ lb) / max(np.linalg.norm(la) * np.linalg.norm(lb), 1e-300), -1.0, 1.0)))
        shape = sc.fillet_section_shape(SECTIONS[section], form, theta)   # as Arc (Chord) (FILLET_THEO_2027.md)
        cvs = np.array([Kt + x * la + y * lb for x, y in shape])
        if np.linalg.norm(cvs[0] - ca) > np.linalg.norm(cvs[-1] - ca):
            cvs = cvs[::-1]
        da = sc.surface_closest(A, tuple(map(float, ca)))
        db = sc.surface_closest(B, tuple(map(float, cb)))
        inside = da[2] < 1e-6 * (1.0 + size) and db[2] < 1e-6 * (1.0 + size)
        return cvs, (da[0], da[1]), (db[0], db[1]), inside, all(
            S[2][S[0]] <= q[0] <= S[2][-S[0] - 1] and S[3][S[1]] <= q[1] <= S[3][-S[1] - 1] for S, q in ((Ae, uva), (Be, uvb)))

    probe = np.linspace(0.0, Ltot, 41)
    flags = [station(float(s))[3] for s in probe]
    if ring and flags[0] and not all(flags):    # the ring leaves the surfaces somewhere: it starts there
        turn(int(np.argmin(np.abs(sl - probe[flags.index(False)]))))
        flags = [station(float(s))[3] for s in probe]

    def crossing(s_in, s_out):
        for _ in range(40):
            m = 0.5 * (s_in + s_out)
            if station(m)[3]:
                s_in = m
            else:
                s_out = m
        return s_in
    for _again in range(3 if pts is not None and not ring else 1):
        ins = [k for k, f in enumerate(flags) if f]
        if not ins:
            raise ValueError("the fillet's contacts do not lie on the surfaces")
        k0, k1 = ins[0], ins[-1]
        s0 = crossing(float(probe[k0]), float(probe[k0 - 1])) if k0 > 0 else 0.0
        s1 = crossing(float(probe[k1]), float(probe[k1 + 1])) if k1 < len(probe) - 1 else Ltot
        if pts is not None and not ring and _again < 2:     # the lengths counted between these ends
            frame[:] = [s0, s1]
            flags = [station(float(s))[3] for s in probe]
    if ends and not ring:                       # as far as the longer surfaces go
        good = [station(float(s))[4] for s in probe]
        while k0 > 0 and good[k0 - 1]:
            k0 -= 1
        while k1 < len(probe) - 1 and good[k1 + 1]:
            k1 += 1
        s0, s1 = min(s0, float(probe[k0])), max(s1, float(probe[k1]))
    span = max(s1 - s0, 1e-300)
    table = {}

    def rows_at(ps):
        for q in ps:
            q = round(float(q), 12)
            if q not in table:
                table[q] = station(s0 + q * span)
    rows_at(np.linspace(0.0, 1.0, 41))
    du = 5

    def fit(inner):
        bounds = [0.0] + list(inner) + [1.0]
        for b0, b1 in zip(bounds[:-1], bounds[1:]):
            rows_at(np.linspace(b0, b1, du + 4))
        ps = np.array(sorted(table))
        tr = np.array([table[q][0] for q in ps])
        knots, C = _fit_tracks(ps, tr, inner, du)
        from .fflange import _basis
        got = np.einsum('ij,jkl->ikl', _basis(knots, du, ps), C)
        dev = np.max(np.linalg.norm(got - tr, axis=2), axis=1)
        idx = np.clip(np.searchsorted(bounds, ps, side="right") - 1, 0, len(bounds) - 2)
        errs = [float(dev[idx == i].max()) if np.any(idx == i) else 0.0 for i in range(len(bounds) - 1)]
        return knots, C, errs

    def built(tol, closer):
        """The fillet fitted within `tol`: (fillet, contact uv on A, on B)."""
        inner, _log = halving_spans(lambda inn: fit(inn)[2], tol, 100)
        knots, C, _errs = fit(inner)
        ps = sorted(table)
        ua = [tuple(map(float, table[q][1])) for q in ps]
        ub = [tuple(map(float, table[q][2])) for q in ps]
        if ring:
            ua, ub = _seam_ends(ua, dom[0], ca_), _seam_ends(ub, dom[1], cb_)
        nsec = C.shape[1]
        dsec = nsec - 1
        ksec = [0.0] * nsec + [1.0] * nsec
        G = C.transpose(1, 0, 2)                # U across (the section), V along
        f = (dsec, du, ksec, list(knots), nsec, C.shape[0], [tuple(map(float, q)) for q in G.reshape(-1, 3)], None)
        if ends and not ring:
            return sc.surface_fillet_ends(f, A, B, tol=tol, **ends, **({"closer": True} if closer else {}))
        return f, ua, ub
    # where the result misses its surfaces it is fitted once more, closer (as the core's fillets; `within`: surftools.held)
    limit = spec.get("within") or math.inf

    def over(res):
        gap, angle = sc.surface_fillet_miss(res[0], A, B)
        return max(gap / limit, angle / 0.1)
    best = built(5.0 * _tol(), False)
    was = least = over(best)
    for share in (0.5, 0.1):
        if least <= 1.0:
            break
        try:
            new = built(share * _tol(), True)
        except ValueError:
            break
        x = over(new)
        if x <= 1.0 or x < 0.5 * was and x < least:
            best, least = new, x
    return best
