# SPDX-License-Identifier: GPL-3.0-or-later
"""How well the smaller principal radius can be read off a tessellated cap (sphere, cylinder, ellipsoid; triangles of 1, 2, 5 mm; noise 0
and 0.01 mm): Surface From Mesh's least_radius, the same after Mesh Smooth, and a quadric fitted to the points round a vertex (written here
only for the comparison, not part of the add-on). Results: notes/c6_contact.md.

    python dev/run_checks.py --script dev/study_mesh_radius.py"""
import numpy as np, sys, math, time
from mathutils.kdtree import KDTree
ms = __import__(M + ".meshselect", fromlist=["x"]); mc = __import__(M + ".meshcore", fromlist=["x"])
rng = np.random.default_rng(1)
W = 24.0                                     # half width of the caps, mm
def cap(kind, h, noise):
    n = int(round(2 * W / h))
    x, y = np.meshgrid(np.linspace(-W, W, n + 1), np.linspace(-W, W, n + 1), indexing="ij")
    j = 0.25 * h * rng.uniform(-1, 1, (2, n + 1, n + 1)); j[:, [0, -1]] = 0; j[:, :, [0, -1]] = 0
    x, y = (x + j[0]).ravel(), (y + j[1]).ravel()
    if kind == "sphere 60":
        z = np.sqrt(3600 - x*x - y*y); N = np.stack([x, y, z], 1) / 60; R = np.full(len(x), 60.0)
    elif kind == "cylinder 60":
        z = np.sqrt(3600 - x*x); N = np.stack([x, 0*x, z], 1) / 60; R = np.full(len(x), 60.0)
    else:                                    # ellipsoid 120, 80, 70
        a, b, c = 120., 80., 70.
        z = c * np.sqrt(1 - (x/a)**2 - (y/b)**2)
        g = np.stack([x/a**2, y/b**2, z/c**2], 1); q = np.linalg.norm(g, axis=1); N = g / q[:, None]
        H = np.diag([1/a**2, 1/b**2, 1/c**2])
        R = np.empty(len(x))
        for i in range(len(x)):
            P_ = np.eye(3) - np.outer(N[i], N[i]); k = np.linalg.eigvalsh(P_ @ H @ P_) / q[i]; R[i] = 1 / np.abs(k).max()
    P = np.stack([x, y, z], 1) + N * rng.normal(0, noise, len(x))[:, None] if noise else np.stack([x, y, z], 1)
    q = (np.arange(n)[:, None] * (n + 1) + np.arange(n)[None]).ravel()
    T = np.concatenate([np.stack([q, q+n+1, q+n+2], 1), np.stack([q, q+n+2, q+1], 1)])
    inner = (np.abs(x) < W - 9) & (np.abs(y) < W - 9)
    return P, T, R, inner
def per_vertex(P, T):
    r = ms.least_radius(P, T); k = 1 / r
    o = np.argsort(T.ravel(), kind="stable"); v = T.ravel()[o]; kk = np.repeat(k, 3)[o]
    s = np.searchsorted(v, np.arange(len(P) + 1))
    return r, np.array([1 / np.median(kk[s[i]:s[i+1]]) if s[i+1] > s[i] else np.inf for i in range(len(P))])
def vnormals(P, T):
    n = np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]); o = np.zeros_like(P)
    for i in range(3): np.add.at(o, T[:, i], n)
    return o / np.linalg.norm(o, axis=1)[:, None]
def quadric(P, T, rho, at):
    N = vnormals(P, T); t = KDTree(len(P))
    for i, p in enumerate(P.tolist()): t.insert(p, i)
    t.balance(); out = []
    for i in at:
        Q = P[[h[1] for h in t.find_range(P[i].tolist(), rho)]] - P[i]
        n = N[i]; e = np.eye(3)[np.argmin(np.abs(n))]; u = np.cross(n, e); u /= np.linalg.norm(u); v = np.cross(n, u)
        a, b, c = Q @ u, Q @ v, Q @ n
        if len(a) < 7: out.append(np.nan); continue
        s = np.linalg.lstsq(np.stack([a*a/2, a*b, b*b/2, a, b, 1 + 0*a], 1), c, rcond=None)[0]
        fx, fy = s[3], s[4]; g = 1 + fx*fx + fy*fy
        I = np.array([[1+fx*fx, fx*fy], [fx*fy, 1+fy*fy]]); II = np.array([[s[0], s[1]], [s[1], s[2]]]) / math.sqrt(g)
        out.append(1 / np.abs(np.linalg.eigvals(np.linalg.solve(I, II))).max())
    return np.array(out)
def say(tag, got, R):
    e = got / R - 1
    print(f"STUDY {tag:58s} error median {100*np.nanmedian(e):7.1f} %  5..95 % {100*np.nanpercentile(e,5):7.1f} .. {100*np.nanpercentile(e,95):7.1f}  "
          f"red though 25 % larger than Radius {100*np.nanmean(got <= R/1.25):5.1f} %  green though 20 % smaller {100*np.nanmean(got > R/0.8):5.1f} %")
for kind in ("sphere 60", "cylinder 60", "ellipsoid 120 80 70"):
    for h in (1.0, 2.0, 5.0):
        for noise in (0.0, 0.01):
            P, T, R, inner = cap(kind, h, noise); at = np.flatnonzero(inner); at = at if len(at) < 400 else rng.choice(at, 400, False)
            tag = f"{kind}, {h:g} mm, noise {noise:g}: "
            r, rv = per_vertex(P, T)
            tri = inner[T].all(1); say(tag + "per triangle", r[tri], R[T[tri]].mean(1))
            say(tag + "median at a vertex", rv[at], R[at])
            if noise:
                Ps, _n = mc.smooth(P, T, 3, 0.0, np.zeros(len(P), bool)); say(tag + "Mesh Smooth x3, median", per_vertex(Ps, T)[1][at], R[at])
            for rho in (3 * h, 6.0, 9.0):
                if rho >= 1.9 * h: say(tag + f"quadric within {rho:g} mm", quadric(P, T, rho, at), R[at])
V, T, *_ = cap("sphere 60", 0.1, 0.0)
t = time.perf_counter(); ms.least_radius(V, T); print("STUDY time least_radius", len(T), "triangles", round(time.perf_counter() - t, 2), "s")
