# SPDX-License-Identifier: GPL-3.0-or-later
"""Stitch And Seam (Alias Surfaces palette): seams, bulges, grooves and stitches along curves on surface.

Alias' tool clip: "Automates the creation of seams and stitching." Measured in Alias 2027 on a flat plate with a
straight seam (alias_check/STITCH_SEAM_2027.md), defaults (French seam):

- a group `autostitch` with two seam surfaces (`seam` on the side n x t of the curve, `seam#2` on the other),
  degree 5 x 5, 1 span along (straight seam) x 15 spans across, from the strip's outer edge (V = 0) to the seam
  line; the strip is Seam Offset + Groove Size wide on each side (12 mm); with Flow Control Extend they run to
  the surface's edges;
- the profile across (d = distance from the seam line): down to -Seam Depth at the seam (a steep dip), a bulge
  of 0.73 x Bulge Size about Offset / 3 from the seam, a shallow groove (about 0.06 mm deep, 1.3 mm wide at
  Groove Size 2) around the stitch line at d = Seam Offset, flat (on the surface) out to the strip's edge;
- one shell of stitches per side: a stitch is a thread of Stitch Diameter, Stitch Length long, flat on top and
  diving into the groove at both ends; pitch = Length + Spacing + Diameter, floor(seam length / pitch) stitches
  centred along the seam;
- the surface under the strip is trimmed away (Trim Type Automatic).

The profile below reproduces Alias' default section within about 0.04 mm (fitted to it); how Alias scales it
with Seam Shape, Bulge Size and Groove Size, the stitch cross-section (Tautness), and the Deck and Baseball seams
were not measured: they follow the help text and are marked as such in the catalogue.
"""

import json
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, StringProperty

from .tuboffset import TRIM_TYPES, TUBE_CVS, _continue, _extended, _knots, _sample_curve, cut_strip, fit_along

STITCH_KEY = "sc_stitch"          # on the group empty: the build spec (history)

SEAM_TYPES = [("FRENCH", "French", "Both sides roll into the seam, with grooves and top-stitching (Alias' default)"),
              ("DECK", "Deck", "Similar to a flat fell seam: one side rolls into the seam (Flip Seam Side: the other)"),
              ("JOIN", "Join", "Both sides roll into the seam, no top-stitching"),
              ("BASEBALL", "Baseball", "Both sides roll into the seam, stitches across it"),
              ("NONE", "None", "Stitches with no seam")]
FLOWS = [("DEFAULT", "Default", "The end edges stay perpendicular to the curve on surface"),
         ("EXTEND", "Extend", "The end edges are extended to the surface's edges (Alias' default)"),
         ("CONNECT", "Connect", "The end edges meet the surface's edges (built as Extend)"),
         ("EDGE_ALIGN", "Edge Align", "The end edges follow the surface's edges (built as Extend)")]

# The seam side's profile, fitted to Alias' default section (alias_check/STITCH_SEAM_2027.md):
DIP_W = 0.7                       # the seam dip decays as exp(-d / (DIP_W x Seam Depth x Seam Shape))
BULGE_C = (1.89644, -1.78847, 6.80929, -6.39192)   # bulge / Bulge Size = sqrt(x)(1 - x)(c0 + c1 s + c2 s^2 + c3 s^3)
GROOVE_DEPTH = 0.038              # x Groove Size (0.0263 measured; the 15-span fit smooths it to Alias' 0.059 mm)
GROOVE_WIDTH = 0.65               # x Groove Size
SPANS_ACROSS = 15                 # Alias: 15 spans across, degree 5
NO_BULGE = 1e-5                   # m: "a Bulge Size of 0.0100 is applied to the other" side (Alias' help)
STITCH_TOP = 0.75                 # the stitch's top above the groove, x Stitch Diameter
STITCH_END = 0.408                # each end runs on past Length / 2 by this x Diameter (Alias' box: 10.8156 at L 10)


# --------------------------------------------------------------------------- the profile

def profile(d, side):
    """Height above the surface at distance d (array) from the seam line for a seam side (dict: depth,
    dip_w, bulge, offset, groove)."""
    d = np.asarray(d, dtype=float)
    h = np.zeros_like(d)
    if side["depth"] > 0.0:
        h -= side["depth"] * np.exp(-d / max(side["dip_w"], 1e-12))
    O = side["offset"]
    x = np.clip(d / O, 0.0, 1.0)
    s = np.sqrt(x)
    c0, c1, c2, c3 = BULGE_C
    h += side["bulge"] * s * (1.0 - x) * (c0 + c1 * s + c2 * s * s + c3 * s ** 3)
    G = side["groove"]
    if G > 0.0:
        t = (d - O) / (GROOVE_WIDTH * G)
        h -= np.where(np.abs(t) < 0.5, GROOVE_DEPTH * G * np.cos(np.pi * t) ** 2, 0.0)
    return h


def profile_samples(side, W, m=121):
    """m points of the profile from the strip's outer edge (d = W) to the seam (d = 0), evenly spaced along
    the section (it is steep at the seam): (d, h, parameters 0 .. 1)."""
    dd = np.linspace(W, 0.0, 6001)
    hh = profile(dd, side)
    sl = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(dd), np.diff(hh)))])
    t = np.linspace(0.0, 1.0, m)
    s = t * sl[-1]
    return np.interp(s, sl, dd), np.interp(s, sl, hh), t


def across_fitter(t):
    """Least squares fit of section points (at parameters t) by a degree 5 curve with SPANS_ACROSS uniform
    spans, ends exact: (knots, fit(Y) -> CVs)."""
    from .curveedit import basis_matrix
    kv = _knots(5, SPANS_ACROSS)
    B = basis_matrix(kv, 5, t)
    inner = np.linalg.pinv(B[:, 1:-1])

    def fit(Y):
        X = np.zeros((B.shape[1], Y.shape[1]))
        X[0], X[-1] = Y[0], Y[-1]
        X[1:-1] = inner @ (Y - np.outer(B[:, 0], Y[0]) - np.outer(B[:, -1], Y[-1]))
        return X, float(np.linalg.norm(B @ X - Y, axis=1).max())
    return kv, fit


# --------------------------------------------------------------------------- stations along the curve

def _domain(S):
    du, dv, ku, kv = S[0], S[1], S[2], S[3]
    return (ku[du], ku[len(ku) - du - 1]), (kv[dv], kv[len(kv) - dv - 1])


def stations(sc, S, crv, flow0, flow1, rng=(0.0, 1.0), n=41, SX=None, pad=0.0):
    """Frames along a curve on S (as tuboffset.frames_on_surface), over the Modify Range part of the curve,
    continued at an end to S's edge for Flow Extend (when that end lies inside S), and pad further at such an end
    (the centres then lie on SX, S extended): (arc lengths, centres, tangents, sides n x t, normals)."""
    P, T, sl = _sample_curve(sc, crv)
    L = float(sl[-1])
    (u0, u1), (v0, v1) = _domain(S)
    tiny = 1e-7 * max(u1 - u0, v1 - v0)
    Nn = []
    for q in P:
        cu, cv, _d = sc.surface_closest(S, tuple(map(float, q)))
        Nn.append(sc.surface_eval(S, [(cu, cv)])[1][0])
    Nn = np.array(Nn)

    def at(s):
        if 0.0 <= s <= L:
            return [np.array([np.interp(s, sl, A[:, k]) for k in range(3)]) for A in (P, T, Nn)]
        end = 0 if s < 0.0 else 1
        return [_continue(sl, A, s, end)[0] for A in (P, T, Nn)]

    def inside(s):
        cu, cv, _d = sc.surface_closest(S, tuple(map(float, at(s)[0])))
        return u0 + tiny < cu < u1 - tiny and v0 + tiny < cv < v1 - tiny

    def reach(s_end, sign):
        """How far the curve continues from s_end (sign -1: before the start) until it leaves S."""
        step = L / 40.0
        if not inside(s_end + sign * 1e-4 * L):
            return 0.0
        s, k = s_end, 0
        while inside(s + sign * step) and k < 200:
            s += sign * step
            k += 1
        lo, hi = s, s + sign * step
        for _ in range(40):
            mid = 0.5 * (lo + hi)
            lo, hi = (mid, hi) if inside(mid) else (lo, mid)
        return abs(lo - s_end)

    a, b = sorted((min(max(rng[0], 0.0), 1.0) * L, min(max(rng[1], 0.0), 1.0) * L))
    if b - a <= 1e-9 * (1.0 + L):
        raise ValueError("the range along the curve is empty")
    if a <= 0.0 and flow0 != "DEFAULT":
        a -= reach(0.0, -1.0) + pad
    if b >= L and flow1 != "DEFAULT":
        b += reach(L, 1.0) + pad
    ss = np.linspace(a, b, n)
    C, Tt, Sd, NN = [], [], [], []
    for s in ss:
        p, t, nn = at(float(s))
        on = S if SX is None or 0.0 <= s <= L else SX
        cu, cv, _d = sc.surface_closest(on, tuple(map(float, p)))
        (q,), (nq,) = sc.surface_eval(on, [(cu, cv)])
        nn = np.array(nq) if float(np.dot(nq, nn)) >= 0.0 else -np.array(nq)
        nn /= np.linalg.norm(nn)
        t = t - nn * float(t @ nn)
        t /= np.linalg.norm(t)
        C.append(np.array(q)), Tt.append(t), Sd.append(np.cross(nn, t)), NN.append(nn)
    return ss, np.array(C), np.array(Tt), np.array(Sd), np.array(NN)


def _inside_domain(S, uv):
    (u0, u1), (v0, v1) = _domain(S)
    e = 1e-9 * max(u1 - u0, v1 - v0)
    return u0 + e < uv[0] < u1 - e and v0 + e < uv[1] < v1 - e


def strip_line(sc, S, fr, off):
    """The strip's edge at signed distance off from the seam line, as a uv polyline on S: the stations whose
    point lies in S, with the crossing of S's edge (the clamped closest point) at both ends. (uv, points)"""
    rows = []
    for c, sd in zip(fr[1], fr[3]):
        cu, cv, _d = sc.surface_closest(S, tuple(map(float, c + off * sd)))
        rows.append(((cu, cv), _inside_domain(S, (cu, cv))))
    ins = [i for i, (_uv, f) in enumerate(rows) if f]
    if not ins:
        return [], []
    i0, i1 = max(ins[0] - 1, 0), min(ins[-1] + 1, len(rows) - 1)
    uv = [rows[i][0] for i in range(i0, i1 + 1)]
    return uv, [tuple(p) for p in sc.surface_eval(S, uv)[0]]


def _frame_at(fr, s):
    ss = fr[0]
    out = [np.array([np.interp(s, ss, A[:, k]) for k in range(3)]) for A in fr[1:]]
    c, t, _sd, nn = out
    nn /= np.linalg.norm(nn)
    t = t - nn * float(t @ nn)
    t /= np.linalg.norm(t)
    return c, t, np.cross(nn, t), nn


def _foot(sc, SX, q, n_ref):
    """The point of SX closest to q and SX's normal there, turned to the side of n_ref."""
    cu, cv, _d = sc.surface_closest(SX, tuple(map(float, q)))
    (p,), (nq,) = sc.surface_eval(SX, [(cu, cv)])
    nq = np.array(nq)
    if float(nq @ n_ref) < 0.0:
        nq = -nq
    return np.array(p), nq / np.linalg.norm(nq)


# --------------------------------------------------------------------------- seam surfaces

def seam_surface(sc, SX, fr, side, sigma, half_gap, W, up, tol, m=121):
    """One seam side as a surface: U along the seam, V across from the strip's outer edge to the seam line.
    sigma +1: the side n x t; up -1: Flip Surface Side. (surface, spans along, deviation)"""
    dd, hh, t = profile_samples(side, W, m)
    kv, fit = across_fitter(t)
    dc = np.linspace(W, 0.0, 25)                         # projected; the samples between take their uv from these
    rows, dev_x = [], 0.0
    for c, sd, nn in zip(fr[1], fr[3], fr[4]):
        cl = sc.face_closest_many(SX, [], [tuple(map(float, c + sigma * (half_gap + d) * sd)) for d in dc])
        uv = [(float(np.interp(d, dc[::-1], [r[0] for r in cl][::-1])),
               float(np.interp(d, dc[::-1], [r[1] for r in cl][::-1]))) for d in dd]
        P, N = (np.array(a) for a in sc.surface_eval(SX, uv))
        N /= np.linalg.norm(N, axis=1)[:, None]
        N[(N @ nn) < 0.0] *= -1.0
        X, e = fit(P + (up * hh)[:, None] * N)
        rows.append(X)
        dev_x = max(dev_x, e)
    ku, Q, spans, dev = fit_along(fr, np.array(rows), tol)
    nu, nv = Q.shape[0], Q.shape[1]
    surf = (5, 5, list(ku), list(kv), nu, nv, [tuple(map(float, q)) for q in Q.reshape(-1, 3)], None)
    nrm = np.array(sc.surface_eval(surf, [(0.5, 0.5)])[1][0])
    if float(nrm @ fr[4][len(fr[4]) // 2]) * up < 0.0:        # normals along the surface's (as the bulge)
        Q = Q[::-1]
        ku = [ku[0] + ku[-1] - x for x in reversed(ku)]
        surf = (5, 5, list(ku), list(kv), nu, nv, [tuple(map(float, q)) for q in Q.reshape(-1, 3)], None)
    return surf, spans, max(dev, dev_x)


# --------------------------------------------------------------------------- stitches

def stitch_positions(length, pitch):
    """Arc lengths of the stitch centres from the start: floor(length / pitch) stitches, centred (Alias)."""
    n = int(math.floor(length / pitch + 1e-9))
    if n < 1:
        return []
    first = 0.5 * (length - (n - 1) * pitch)
    return [first + i * pitch for i in range(n)]


def stitch_surface(sc, SX, frame, base_height, spec, angle, tol, K=25):
    """One stitch around the point frame = (centre on the surface, tangent, side, normal), running along the
    tangent turned by angle (radians) about the normal. base_height(q) gives the seam's height at a surface
    point q (the stitch lies in the groove). A closed degree 5 x 7 surface."""
    c, t, _sd, nn = frame
    up = spec["up"]
    Dm, L, tau = spec["stitch_diameter"], spec["stitch_length"], spec["tautness"]
    a = 0.5 * Dm
    b = 0.5 * Dm * (1.0 - 0.3 * tau)                     # flatter as it is pulled tighter (Alias' help)
    cz = STITCH_TOP * Dm - b                             # centre height in the middle
    X = 0.5 * L + STITCH_END * Dm
    x0 = (0.376 + 0.5 * tau) * 0.5 * L                    # the flat middle (6.26 of 10.5 mm at Tautness 0.5)
    drop = cz + b + 0.1 * Dm                             # the ends dive under the seam surface
    tr = math.cos(angle) * t + math.sin(angle) * np.cross(nn, t)
    xs = np.linspace(-X, X, K)
    tracks = []
    for x in xs:
        p, nq = _foot(sc, SX, c + x * tr, nn)
        u = max(0.0, (abs(x) - x0) / (X - x0))
        hc = base_height(p) + cz - drop * u * u
        nz = up * nq
        tt = tr - nq * float(tr @ nq)
        tt /= np.linalg.norm(tt)
        sd = np.cross(nz, tt)
        o = p + up * hc * nq
        tracks.append([o + a * cs * sd + b * cn * nz for cs, cn in reversed(TUBE_CVS)])   # normals outward
    ku, Q, _spans, _dev = fit_along((xs,), np.array(tracks), tol)
    kv = [0.0] * 8 + [1.0] * 8
    return (5, 7, list(ku), kv, Q.shape[0], Q.shape[1], [tuple(map(float, q)) for q in Q.reshape(-1, 3)], None)


def _bilinear(H, a, b):
    """H sampled on the unit square's grid, interpolated at (a, b) (arrays)."""
    nu, nv = H.shape
    x = np.clip(a, 0.0, 1.0) * (nu - 1)
    y = np.clip(b, 0.0, 1.0) * (nv - 1)
    i = np.minimum(x.astype(int), nu - 2)
    j = np.minimum(y.astype(int), nv - 2)
    fx, fy = x - i, y - j
    return (H[i, j] * (1 - fx) * (1 - fy) + H[i + 1, j] * fx * (1 - fy) + H[i, j + 1] * (1 - fx) * fy
            + H[i + 1, j + 1] * fx * fy)


def visible_cap(sc, T, seams, n_up, nu=41, nv=29, rays=96):
    """Alias' Trim Stitches / Trim Seams: the part of the stitch T above its seam surface(s), seen along n_up (the
    seam side's normal). Returns (loop in T's uv, {seam index: loop in that seam's uv, or None where the boundary
    leaves it}) or None when T lies wholly above or wholly below. The region is found from its middle along rays
    in T's (normalised) uv: the seam surfaces meet T where the height above them changes sign."""
    n_up = np.asarray(n_up, dtype=float)
    n_up = n_up / np.linalg.norm(n_up)
    du, dv, ku, kv = T[0], T[1], T[2], T[3]
    u0, u1, v0, v1 = ku[du], ku[-du - 1], kv[dv], kv[-dv - 1]

    mid = sc.surface_eval(T, [(0.5 * (u0 + u1), 0.5 * (v0 + v1))])[0][0]
    seeds = []                                   # every ray starts from the seam's point under T's middle
    for Sm in seams:
        g = sc.surface_ray_many(Sm, [tuple(map(float, mid))], tuple(map(float, n_up)))[0]
        seeds.append((g[0], g[1]) if g is not None else tuple(sc.surface_closest(Sm, tuple(map(float, mid)))[:2]))

    shift = [0.0]                                # T is closed in v: b counted from its most hidden row

    def height(ab):
        uv = [(u0 + (u1 - u0) * a, v0 + (v1 - v0) * ((b + shift[0]) % 1.0)) for a, b in ab]
        P = np.array(sc.surface_eval(T, uv)[0])
        h = np.full(len(P), np.inf)
        hit = [None] * len(P)
        pts = [tuple(map(float, q)) for q in P]
        for k, Sm in enumerate(seams):
            r = sc.surface_ray_many(Sm, pts, tuple(map(float, n_up)), [seeds[k]] * len(pts))
            ok = [i for i, x in enumerate(r) if x is not None]
            if not ok:
                continue
            Q = np.array(sc.surface_eval(Sm, [r[i][:2] for i in ok])[0])
            hh = (P[ok] - Q) @ n_up
            for j, i in enumerate(ok):
                if hh[j] < h[i]:
                    h[i], hit[i] = hh[j], (k, (float(r[i][0]), float(r[i][1])))
        return h, hit

    A, B = np.meshgrid(np.linspace(0, 1, nu), np.linspace(0, 1, nv), indexing="ij")
    H, _ = height(np.stack([A.ravel(), B.ravel()], axis=1))
    H = H.reshape(nu, nv)
    if not np.isfinite(H).any() or (H > 0).all() or (H <= 0).all():
        return None
    big = 10.0 * float(np.abs(H[np.isfinite(H)]).max())
    H = np.where(np.isfinite(H), H, big)
    js = int(np.argmin(H[:, :-1].max(axis=0)))
    shift[0] = js / (nv - 1)
    Hc = np.roll(H[:, :-1], -js, axis=1)
    H = np.concatenate([Hc, Hc[:, :1]], axis=1)
    pos = H > 0
    c = np.array([A[pos].mean(), B[pos].mean()])
    if _bilinear(H, np.array([c[0]]), np.array([c[1]]))[0] <= 0:
        i, j = np.unravel_index(int(np.argmax(H)), H.shape)
        c = np.array([A[i, j], B[i, j]])
    th = np.linspace(0.0, 2 * np.pi, rays, endpoint=False)
    D = np.stack([np.cos(th), np.sin(th)], axis=1)
    with np.errstate(divide="ignore"):
        lim = np.min(np.where(D > 0, (1.0 - c) / np.where(D > 0, D, 1), np.where(D < 0, -c / np.where(D < 0, D, 1),
                                                                                    np.inf)), axis=1)
    ts = np.linspace(0.0, 1.0, 201)
    lo, hi, edge = np.zeros(rays), lim.copy(), np.ones(rays, bool)
    for r in range(rays):
        t = ts * lim[r]
        hv = _bilinear(H, c[0] + t * D[r, 0], c[1] + t * D[r, 1])
        neg = np.nonzero(hv <= 0)[0]
        if len(neg):
            k = int(neg[0])
            lo[r], hi[r], edge[r] = t[max(k - 1, 0)], t[k], False
    act = ~edge
    if act.any():                                # the crossing refined on the surfaces themselves
        lo2, hi2 = np.maximum(lo[act] - 0.02 * lim[act], 0.0), np.minimum(hi[act] + 0.02 * lim[act], lim[act])
        for _ in range(16):
            m = 0.5 * (lo2 + hi2)
            h, _ = height(c + m[:, None] * D[act])
            up = h > 0
            lo2, hi2 = np.where(up, m, lo2), np.where(up, hi2, m)
        tt = lim.copy()
        tt[act] = 0.5 * (lo2 + hi2)
    else:
        tt = lim.copy()
    ab = c + tt[:, None] * D
    _h, hits = height(ab)
    cut = 1.0 - shift[0]                         # where b + shift passes T's own seam (v1 -> v0)
    pieces = [(ab, 0.0)]                         # (polygon, offset): v at b + shift + offset
    if shift[0] > 0.0 and (ab[:, 1] > cut).any() and (ab[:, 1] < cut).any():
        pieces = [(_clip_b(ab, cut, below=True), 0.0), (_clip_b(ab, cut, below=False), -1.0)]
    elif shift[0] > 0.0 and (ab[:, 1] >= cut).all():
        pieces = [(ab, -1.0)]
    loops = []
    for pc, off in pieces:
        if len(pc) < 3:
            continue
        b = np.clip(pc[:, 1] + shift[0] + off, 0.0, 1.0)
        loops.append([(u0 + (u1 - u0) * a, v0 + (v1 - v0) * bb) for a, bb in zip(pc[:, 0], b)])
    seam_loops = {}
    for k in range(len(seams)):
        if all(x is not None and x[0] == k for x in hits):
            seam_loops[k] = [x[1] for x in hits]
        else:
            seam_loops[k] = None
    return loops, seam_loops


def _clip_b(P, cut, below):
    """The polygon P (n x 2) clipped to b <= cut (below) or b >= cut (Sutherland-Hodgman, one line)."""
    out = []
    n = len(P)
    keep = (lambda q: q[1] <= cut) if below else (lambda q: q[1] >= cut)
    for i in range(n):
        p, q = P[i], P[(i + 1) % n]
        if keep(p):
            out.append(p)
        if keep(p) != keep(q):
            t = (cut - p[1]) / (q[1] - p[1])
            out.append(p + t * (q - p))
    return np.array(out)


# --------------------------------------------------------------------------- the whole build

def side_specs(spec):
    """The two seam sides {+1: A, -1: B}: profile parameters, or None where the type builds no seam there."""
    st = spec["seam_type"]
    D = spec["seam_depth"]
    base = {"depth": D, "dip_w": DIP_W * spec["seam_shape"] * max(D, 1e-12), "offset": spec["seam_offset"]}
    out = {}
    for sig, tag in ((1.0, "a"), (-1.0, "b")):
        if st == "NONE":
            out[sig] = None
            continue
        bulge = spec["bulge_size"] if spec["bulge_" + tag] else spec["no_bulge"]
        groove = spec["groove_size"] if (st == "FRENCH" and spec["groove_" + tag]) else 0.0
        if st == "DECK" and (sig > 0) == bool(spec["flip_seam_side"]):
            bulge = spec["no_bulge"]                     # the flat side of a deck seam
        width = spec["seam_offset"] + (spec["groove_size"] if st == "FRENCH" else 0.0)
        out[sig] = dict(base, bulge=bulge, groove=groove, width=width)
    return out


def compute(sc, crv, S, spec):
    """Everything Stitch And Seam builds for one curve on S: {"seams": [(sigma, surface)], "stitches":
    {sigma: [surfaces]}, "lines": {sigma: (uv, points)} (the strip's edges), "notes": [...]}"""
    sides = side_specs(spec)
    W = max([s["width"] for s in sides.values() if s] + [spec["seam_offset"]])
    g2 = 0.5 * spec["seam_gap"]
    L0 = float(_sample_curve(sc, crv, 41)[2][-1])
    SX = _extended(sc, S, 4.0 * (W + g2) + 0.2 * L0)
    rng = (spec["range_start"], spec["range_end"]) if spec["modify_range"] else (0.0, 1.0)
    fr = stations(sc, S, crv, spec["flow_start"], spec["flow_end"], rng, SX=SX)
    ss = fr[0]
    length = float(ss[-1] - ss[0])
    fr_lines = stations(sc, S, crv, spec["flow_start"], spec["flow_end"], rng, n=81, SX=SX, pad=2.0 * (W + g2))
    up = -1.0 if spec["flip_surface_side"] else 1.0
    tol = spec["tol"]
    out = {"seams": [], "stitches": {}, "lines": {}, "notes": []}
    for sig, side in sides.items():
        if side is None:
            continue
        surf, spans, dev = seam_surface(sc, SX, fr, side, sig, g2, side["width"], up, tol)
        out["seams"].append((sig, surf))
        if dev > 10.0 * tol:
            out["notes"].append(f"seam {'A' if sig > 0 else 'B'}: deviation {dev:.3g}")
        uv, pts = strip_line(sc, S, fr_lines, sig * (g2 + side["width"]))
        if len(uv) >= 2:
            out["lines"][sig] = (uv, pts)

    st = spec["seam_type"]
    if st not in ("FRENCH", "BASEBALL", "NONE"):
        return out
    Dm, Ls = spec["stitch_diameter"], spec["stitch_length"]
    pitch = Ls + spec["stitch_spacing"] + Dm
    centres = stitch_positions(length, pitch)
    stol = max(tol, 0.02 * Dm) if spec["quick_stitch"] else tol
    sspec = {"up": up, "stitch_diameter": Dm, "stitch_length": Ls, "tautness": spec["tautness"]}
    jit = np.random.default_rng(1).uniform(-1.0, 1.0, len(centres)) if spec["add_jitter"] else np.zeros(len(centres))

    def angle(i, extra=0.0):
        return math.radians(spec["stitch_angle"] + spec["stitch_jitter"] * jit[i]) + extra

    def seam_height(side, c, sd):
        """The seam side's height at a surface point p near the station (c, sd): the stitch lies in it."""
        if side is None:
            return lambda p: 0.0
        return lambda p: float(profile([max(0.0, abs(float((p - c) @ sd)) - g2)], side)[0])

    rows = []
    if st == "FRENCH":
        rows = [(sig, sig * (g2 + spec["seam_offset"])) for sig, tag in ((1.0, "a"), (-1.0, "b"))
                if spec["stitch_" + tag]]
    elif st == "NONE" and (spec["stitch_a"] or spec["stitch_b"]):
        rows = [(1.0, 0.0)]
    ups = {}
    for sig, off in rows:
        made, ups[sig] = [], []
        for i, s0 in enumerate(centres):
            c, t, sd, nn = _frame_at(fr, ss[0] + s0)
            p, nq = _foot(sc, SX, c + off * sd, nn)
            hfun = seam_height(sides.get(sig) if st == "FRENCH" else None, c, sd)
            made.append(stitch_surface(sc, SX, (p, t, sd, nq), hfun, sspec, angle(i), stol))
            ups[sig].append(up * np.asarray(nq, dtype=float))
        out["stitches"][sig] = made
    if st == "BASEBALL" and (spec["stitch_a"] or spec["stitch_b"]):
        made = []
        for i, s0 in enumerate(centres):
            c, t, sd, nn = _frame_at(fr, ss[0] + s0)
            ends = [sides[sg] for sg in (1.0, -1.0) if sides.get(sg)]
            hb = max(float(profile([0.5 * Ls], e)[0]) for e in ends) if ends else 0.0
            made.append(stitch_surface(sc, SX, (c, t, sd, nn), lambda p, hb=hb: hb, sspec,
                                       angle(i, math.pi / 2.0), stol))
            ups.setdefault(1.0, []).append(up * np.asarray(nn, dtype=float))
        out["stitches"][1.0] = made
    trim_st, trim_se = spec.get("trim_stitch", True), spec.get("trim_seam", False)
    seam_of = dict(out["seams"])
    if (trim_st or trim_se) and seam_of:        # Alias' Trim Stitches / Trim Seams
        out["stitch_trims"], out["seam_holes"] = {}, {g: [] for g in seam_of}
        skipped = 0
        for sig, lst in out["stitches"].items():
            sgs = [sig] if st == "FRENCH" else list(seam_of)
            sgs = [g for g in sgs if g in seam_of]
            trims = []
            for T, n_up in zip(lst, ups.get(sig, [])):
                cap = visible_cap(sc, T, [seam_of[g] for g in sgs], n_up) if sgs else None
                trims.append(cap[0] if cap and trim_st else None)   # loops
                if cap and trim_se:
                    for k, lp in cap[1].items():
                        if lp is not None:
                            out["seam_holes"][sgs[k]].append(lp)
                        elif len(sgs) == 1:
                            skipped += 1
            out["stitch_trims"][sig] = trims
        if skipped:
            out["notes"].append(f"Trim Seams: {skipped} stitch(es) reach past the seam surface; not cut out")
    return out


# --------------------------------------------------------------------------- Blender objects

def _clear_outputs(group):
    """Remove what a build made under its group (history: before rebuilding)."""
    spec = json.loads(group[STITCH_KEY])
    for o in [o for o in group.children_recursive]:
        try:
            me = o.data
            bpy.data.objects.remove(o)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
        except ReferenceError:
            pass
    for name in spec.get("shells", []):
        c = bpy.data.collections.get(name)
        if c is not None and not c.objects:
            bpy.data.collections.remove(c)


def realize(context, spec, crv_ob, so, group=None):
    """Build the seam for one curve on surface so: the group with the seam surfaces and the stitch shells,
    the strip trimmed out of so (Automatic) or curves on surface at its edges. (group, made objects, notes)"""
    from . import create_cage, fresh_displays, rebuild_display, sc
    from .importing import GROUP_KEY, TRIM_KEY, _parent
    from .surfedit import sworld
    from .surftools import curve_world
    from .tuboffset import make_offset_cos, mid_uv, on_surface
    S = sworld(so)
    cw = on_surface(sc, curve_world(crv_ob), S, spec["tol"])
    res = compute(sc, cw, S, spec)
    colls = list(so.users_collection) or [context.scene.collection]
    if group is None:
        group = bpy.data.objects.new("autostitch", None)
        group.empty_display_size = 0.0
        group[GROUP_KEY] = True
        colls[0].objects.link(group)
    made, notes = [], list(res["notes"])

    def add(ob):
        rebuild_display(ob)
        fresh_displays.add(ob.name)
        _parent(ob, group)
        made.append(ob)
        return ob
    names = {1.0: ("seam", "stitch"), -1.0: ("seam#2", "stitch#2")}
    holes = res.get("seam_holes", {})
    for sig, surf in res["seams"]:
        ob = create_cage(names[sig][0], surf, colls)
        if holes.get(sig):                       # Trim Seams: the seam cut where the stitches pass through it
            from .surfedit import current_loops
            ob[TRIM_KEY] = json.dumps({"loops": [[list(map(float, p)) for p in lp]
                                                 for lp in current_loops(ob) + holes[sig]]})
        add(ob)
    shells = []
    for sig, surfs in res["stitches"].items():
        if not surfs:
            continue
        coll = bpy.data.collections.new(names[sig][1])
        colls[0].children.link(coll)
        shells.append(coll.name)
        trims = res.get("stitch_trims", {}).get(sig) or [None] * len(surfs)
        for surf, cap in zip(surfs, trims):
            ob = create_cage(names[sig][1], surf, [coll])
            if cap:                              # Trim Stitches: only the part above the seam surface
                ob[TRIM_KEY] = json.dumps({"loops": [[list(map(float, p)) for p in lp] for lp in cap]})
            ob = add(ob)
            ob["sc_shell"] = coll.name
    # the surface under the strip
    if spec["seam_type"] != "NONE" and 1.0 in res["lines"] and -1.0 in res["lines"]:
        if spec["trim_type"] == "AUTOMATIC":
            if "before" not in spec:
                spec["before"] = json.loads(so[TRIM_KEY])["loops"] if TRIM_KEY in so else None
            ua, ub = res["lines"][1.0][0], res["lines"][-1.0][0]
            if not cut_strip(so, ua, ub, mid_uv(sc, S, cw)):
                hole = [tuple(map(float, p)) for p in list(ua) + list(reversed(ub))]
                if all(_inside_domain(S, p) for p in hole):      # the seam ends inside: cut a hole
                    from .surfedit import current_loops
                    so[TRIM_KEY] = json.dumps({"loops": [[list(p) for p in lp] for lp in current_loops(so) + [hole]]})
                    rebuild_display(so)
                else:
                    notes.append(f"{so.name}: the strip under the seam does not lie in the surface; not trimmed")
        elif spec["trim_type"] == "COS" and not spec.get("cos_made"):
            for sig, tag in ((1.0, "A"), (-1.0, "B")):
                uv, pts = res["lines"][sig]
                made.append(make_offset_cos(context, f"{so.name} seam edge {tag}", sc, uv, pts, so))
            spec["cos_made"] = True
    spec["shells"] = shells
    group[STITCH_KEY] = json.dumps(spec)
    return group, made, notes


_updating = set()


def update_history(name):
    """History: rebuild every Stitch And Seam whose curve or surface is `name` (called with the other history
    updates when an input changes)."""
    from .importing import TRIM_KEY
    from . import rebuild_display
    for g in [o for o in bpy.data.objects if STITCH_KEY in o]:
        try:
            spec = json.loads(g[STITCH_KEY])
        except ValueError:
            continue
        if not spec.get("history") or g.name in _updating:
            continue
        if name not in spec["curves"] and name not in spec["surfaces"]:
            continue
        crv_ob = bpy.data.objects.get(spec["curves"][0])
        so = bpy.data.objects.get(spec["surfaces"][0])
        if crv_ob is None or so is None:
            continue
        _updating.add(g.name)
        try:
            _clear_outputs(g)
            if spec.get("trim_type") == "AUTOMATIC" and "before" in spec:
                before = spec["before"]
                if before:
                    so[TRIM_KEY] = json.dumps({"loops": before})
                elif TRIM_KEY in so:
                    del so[TRIM_KEY]
                rebuild_display(so)
            realize(bpy.context, spec, crv_ob, so, g)
        except (ValueError, ZeroDivisionError, FloatingPointError, np.linalg.LinAlgError) as e:
            g["sc_report"] = f"History: {e}"
        finally:
            _updating.discard(g.name)


# --------------------------------------------------------------------------- operator

class SURFCORE_OT_stitch_seam(bpy.types.Operator):
    """Stitch And Seam (Alias): seam surfaces rolling into a curve on surface, with bulges, grooves and rows of
    stitches; the surface under the seam is trimmed away"""
    bl_idname = "surfcore.stitch_seam"
    bl_label = "Stitch And Seam"
    bl_options = {'REGISTER', 'UNDO'}
    # Seam
    seam_type: EnumProperty(name="Seam Type", items=SEAM_TYPES, default="FRENCH")
    seam_offset: FloatProperty(name="Seam Offset", default=0.01, min=1e-6, unit='LENGTH',
                               description="From the seam to the stitches (Alias: 10 mm)")
    seam_depth: FloatProperty(name="Seam Depth", default=0.001, min=0.0, unit='LENGTH',
                              description="From the curve on surface down to the seam (Alias: 1 mm)")
    seam_shape: FloatProperty(name="Seam Shape", default=1.0, min=0.05, max=10.0,
                              description="Smaller: a tighter seam; larger: a more open seam")
    seam_gap: FloatProperty(name="Seam Gap", default=0.0, min=0.0, unit='LENGTH',
                            description="The space between the two sides at the seam")
    flip_surface_side: BoolProperty(name="Flip Surface Side", default=False,
                                    description="The seam surfaces and stitches on the other side of the surface")
    flip_seam_side: BoolProperty(name="Flip Seam Side", default=False,
                                 description="Deck seam: the seam on the other side of the curve")
    # Flow Control
    flow_start: EnumProperty(name="Start", items=FLOWS, default="EXTEND")
    flow_end: EnumProperty(name="End", items=FLOWS, default="EXTEND")
    modify_range: BoolProperty(name="Modify Range", default=False, description="Build only a part of the curve")
    range_start: FloatProperty(name="Start", default=0.0, min=0.0, max=1.0, precision=4, subtype='FACTOR')
    range_end: FloatProperty(name="End", default=1.0, min=0.0, max=1.0, precision=4, subtype='FACTOR')
    # Bulge
    bulge_a: BoolProperty(name="A", default=True, description="A bulge on side A (n x t of the curve)")
    bulge_b: BoolProperty(name="B", default=True, description="A bulge on side B")
    bulge_size: FloatProperty(name="Bulge Size", default=0.001, min=0.0, unit='LENGTH', description="Alias: 1 mm")
    # Groove
    groove_a: BoolProperty(name="A", default=True, description="French seam: a groove along the stitches on side A")
    groove_b: BoolProperty(name="B", default=True, description="French seam: a groove along the stitches on side B")
    groove_size: FloatProperty(name="Groove Size", default=0.002, min=0.0, unit='LENGTH', description="Alias: 2 mm")
    # Stitches
    stitch_a: BoolProperty(name="A", default=True, description="Stitches on side A (French, Baseball, None)")
    stitch_b: BoolProperty(name="B", default=True, description="Stitches on side B (French)")
    stitch_diameter: FloatProperty(name="Stitch Diameter", default=0.001, min=1e-7, unit='LENGTH',
                                   description="Alias: 1 mm")
    stitch_length: FloatProperty(name="Stitch Length", default=0.01, min=1e-7, unit='LENGTH',
                                 description="Alias: 10 mm")
    stitch_spacing: FloatProperty(name="Stitch Spacing", default=0.001, min=0.0, unit='LENGTH',
                                  description="Alias: 1 mm. Pitch = Length + Spacing + Diameter")
    stitch_angle: FloatProperty(name="Stitch Angle", default=0.0, min=-90.0, max=90.0,
                                description="Turns each stitch about the surface normal (degrees)")
    tautness: FloatProperty(name="Stitch Tautness", default=0.5, min=0.0, max=1.0,
                            description="Higher: flatter, more elliptical stitches")
    quick_stitch: BoolProperty(name="Quick Stitch", default=True, description="Stitches with fewer spans")
    add_jitter: BoolProperty(name="Add Jitter", default=False, description="Vary the stitch angles a little")
    stitch_jitter: FloatProperty(name="Stitch Jitter", default=0.0, min=0.0, max=45.0,
                                 description="How much the stitch angles vary (degrees)")
    # Control options
    trim_type: EnumProperty(name="Trim Type", items=TRIM_TYPES, default="AUTOMATIC")
    trim_stitch: BoolProperty(name="Trim Stitches", default=True,
                              description="The stitches trimmed where they meet the seam surfaces (only the part "
                                          "above shows; Alias' pref mo_auto_stitch_trim_stitch: on; off updates "
                                          "faster)")
    trim_seam: BoolProperty(name="Trim Seams", default=False,
                            description="The seam surfaces trimmed where the stitches pass through them (Alias' pref "
                                        "mo_auto_stitch_trim_seam: off)")
    auto_update: BoolProperty(name="Auto Update", default=False,
                              description="Changed options rebuild at once; off: only when Update is pressed (Alias' "
                                          "pref mo_auto_stitch_auto_update: off)")
    update: BoolProperty(name="Update", default=False, options={'SKIP_SAVE'},
                         description="Apply the changed options (with Auto Update off)")
    sc_applied: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    history: BoolProperty(name="Create History", default=True)
    chain_select: BoolProperty(name="Chain Select", default=False,
                               description="A picked curve on surface brings the curves on surface joined to it "
                                           "tangent-continuously; each gets its seam (Alias' pref "
                                           "mo_auto_stitch_pick_chain: off)")
    create_metadata: BoolProperty(name="Create Metadata", default=True,
                                  description="The seams and stitches keep the settings; picking one and starting "
                                              "Stitch And Seam again loads them (Alias' pref "
                                              "mo_auto_stitch_create_metadata: on)")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def draw(self, context):
        L = self.layout
        b = L.box()
        b.label(text="Seam")
        for p in ("seam_type", "seam_offset", "seam_depth", "seam_shape", "seam_gap", "flip_surface_side"):
            b.prop(self, p)
        if self.seam_type == "DECK":
            b.prop(self, "flip_seam_side")
        b = L.box()
        b.label(text="Flow Control")
        b.prop(self, "flow_start")
        b.prop(self, "flow_end")
        b.prop(self, "modify_range")
        if self.modify_range:
            b.prop(self, "range_start")
            b.prop(self, "range_end")
        b = L.box()
        b.label(text="Bulge")
        r = b.row(align=True)
        r.label(text="Create Bulge:")
        r.prop(self, "bulge_a", toggle=True)
        r.prop(self, "bulge_b", toggle=True)
        b.prop(self, "bulge_size")
        if self.seam_type == "FRENCH":
            b = L.box()
            b.label(text="Groove")
            r = b.row(align=True)
            r.label(text="Create Groove:")
            r.prop(self, "groove_a", toggle=True)
            r.prop(self, "groove_b", toggle=True)
            b.prop(self, "groove_size")
        if self.seam_type in ("FRENCH", "BASEBALL", "NONE"):
            b = L.box()
            b.label(text="Stitches")
            r = b.row(align=True)
            r.label(text="Create Stitch:")
            r.prop(self, "stitch_a", toggle=True)
            r.prop(self, "stitch_b", toggle=True)
            for p in ("stitch_diameter", "stitch_length", "stitch_spacing", "stitch_angle", "tautness",
                      "quick_stitch", "add_jitter"):
                b.prop(self, p)
            if self.add_jitter:
                b.prop(self, "stitch_jitter")
        b = L.box()
        b.label(text="Trim")
        b.prop(self, "trim_stitch")
        b.prop(self, "trim_seam")
        b = L.box()
        b.label(text="Control options")
        b.prop(self, "trim_type")
        b.prop(self, "chain_select")
        b.prop(self, "history")
        b.prop(self, "create_metadata")
        r = b.row()
        r.prop(self, "auto_update")
        if not self.auto_update:
            r.prop(self, "update", toggle=True)

    def spec(self, context):
        from .units import to_units
        keys = ("seam_type", "seam_offset", "seam_depth", "seam_shape", "seam_gap", "flip_surface_side",
                "flip_seam_side", "flow_start", "flow_end", "modify_range", "range_start", "range_end", "bulge_a",
                "bulge_b", "bulge_size", "groove_a", "groove_b", "groove_size", "stitch_a", "stitch_b",
                "stitch_diameter", "stitch_length", "stitch_spacing", "stitch_angle", "tautness", "quick_stitch",
                "add_jitter", "stitch_jitter", "trim_type", "history", "trim_stitch", "trim_seam")
        sp = {k: getattr(self, k) for k in keys}
        sp["no_bulge"] = to_units(NO_BULGE, context.scene)
        sp["tol"] = max(float(getattr(context.scene, "surfcore_tol_position", 1e-5)), 1e-9)
        return sp

    OPTIONS = ("seam_type", "seam_offset", "seam_depth", "seam_shape", "seam_gap", "flip_surface_side",
               "flip_seam_side", "flow_start", "flow_end", "modify_range", "range_start", "range_end", "bulge_a",
               "bulge_b", "bulge_size", "groove_a", "groove_b", "groove_size", "stitch_a", "stitch_b",
               "stitch_diameter", "stitch_length", "stitch_spacing", "stitch_angle", "tautness", "quick_stitch",
               "add_jitter", "stitch_jitter", "trim_type", "history", "trim_stitch", "trim_seam")

    def execute(self, context):
        now = {k: getattr(self, k) for k in self.OPTIONS}
        hold = None
        if not self.auto_update and not self.update and self.sc_applied:
            try:
                hold = json.loads(self.sc_applied)
            except ValueError:
                hold = None
        if hold:
            for k, v in hold.items():
                if k in now:
                    setattr(self, k, v)
        try:
            res = self._execute(context)
        finally:
            if hold:
                for k, v in now.items():
                    setattr(self, k, v)
        if not hold:
            self.sc_applied = json.dumps({k: getattr(self, k) for k in self.OPTIONS})
        self.update = False
        if hold:
            self.report({'INFO'}, "Stitch And Seam: options changed; press Update to apply them (Auto Update off)")
        return res

    def _execute(self, context):
        from . import is_surface, remember_selection
        from .curves import is_sc_curve
        from .surfedit import COS_KEY
        sel = [o for o in context.selected_objects if not o.get("sc_display")]
        crvs = [o for o in sel if is_sc_curve(o)]
        surfs = [o for o in sel if is_surface(o)]
        if not crvs:
            self.report({'INFO'}, "Stitch And Seam: pick the curve(s) on surface")
            return {'CANCELLED'}
        if self.chain_select:                   # Alias: the tangent-continuous curves on surface come too
            from .trimtool import chain_of
            out = []
            for o in crvs:
                for c in [o] + [c for c in chain_of(context, o) if COS_KEY in c]:
                    if c not in out:
                        out.append(c)
            crvs = out
        made, groups, notes = [], [], []
        for crv in crvs:
            so = surfs[0] if surfs else None
            if so is None and COS_KEY in crv:
                so = bpy.data.objects.get(json.loads(crv[COS_KEY]).get("surface", ""))
            if so is None:
                notes.append(f"{crv.name}: not a curve on surface (pick its surface too)")
                continue
            spec = dict(self.spec(context), curves=[crv.name], surfaces=[so.name])
            try:
                g, obs, nt = realize(context, spec, crv, so)
            except (ValueError, ZeroDivisionError, FloatingPointError, np.linalg.LinAlgError) as e:
                self.report({'WARNING'}, f"Stitch And Seam: {crv.name}: {e}")
                continue
            groups.append(g)
            made += obs
            notes += nt
        if not groups:
            if notes:
                self.report({'WARNING'}, "Stitch And Seam: " + "; ".join(notes))
            return {'CANCELLED'}
        for o in context.selected_objects:
            o.select_set(False)
        for o in made:
            if o.name in context.view_layer.objects:
                o.select_set(True)
        if made:
            context.view_layer.objects.active = made[0]
        remember_selection(context.view_layer)
        n_seam = sum(1 for o in made if is_surface(o) and not o.get("sc_shell"))
        n_st = sum(1 for o in made if o.get("sc_shell"))
        n_sh = len({o.get("sc_shell") for o in made if o.get("sc_shell")})
        msg = f"Stitch And Seam: {n_seam} seam surface(s), {n_st} stitch(es) in {n_sh} shell(s)"
        self.report({'WARNING'} if notes else {'INFO'}, msg + ("; " + "; ".join(notes) if notes else ""))
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_stitch_seam,)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
