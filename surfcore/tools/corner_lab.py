# SPDX-License-Identifier: Apache-2.0
"""Ball-corner prototype: fill the 3-sided hole between three G2 edge blends with
three 5x5 Bezier quads meeting at a centre point (least squares on the control points).

Outer edges: rows 0..2 of each quad follow the blend's cross-boundary derivatives
(G2 Align rows, betas chosen so neighbouring sides agree at the hole vertices).
Inner seams ("spokes"): exact degree-5 G1 condition  D_k - D'_{k+1} = c(t) T(t),
c(t) = -t (0 at the outer end, -1 at the centre), weighted by a profile along the seam.
Run:  python3 corner_lab.py <corner_lab binary>
"""
import subprocess
import sys

import numpy as np


def load_blends(exe):
    out = subprocess.run([exe, "blends"], capture_output=True, text=True, check=True).stdout.split("\n")
    blends, k = [], 0
    for _ in range(3):
        du, dv, nu, nv = map(int, out[k].split()); k += 1
        P = np.array([[float(x) for x in out[k + m].split()] for m in range(nu * nv)]).reshape(nu, nv, 3); k += nu * nv
        blends.append(dict(du=du, P=P))
    return blends


def split(A):
    lv = [A]
    while len(lv[-1]) > 1:
        lv.append(0.5 * (lv[-1][1:] + lv[-1][:-1]))
    return np.array([p[0] for p in lv]), np.array([p[-1] for p in lv])[::-1]


def build_loop(blends):
    ends = lambda P: (P[0], P[-1])
    sides = []
    for b, bl in enumerate(blends):
        P, du = bl["P"], bl["du"]
        others = [e for m, o in enumerate(blends) if m != b for row in ends(o["P"]) for e in (row[0], row[-1])]
        score = lambda row: min(min(np.linalg.norm(row[0] - o), np.linalg.norm(row[-1] - o)) for o in others)
        c = 0 if score(P[0]) < score(P[-1]) else P.shape[0] - 1
        if c:
            m1 = du * (P[c] - P[c - 1]); m2 = du * (du - 1) * (P[c] - 2 * P[c - 1] + P[c - 2]); edge = "U1"
        else:
            m1 = du * (P[0] - P[1]); m2 = du * (du - 1) * (P[0] - 2 * P[1] + P[2]); edge = "U0"
        sides.append(dict(b=b, edge=edge, R=P[c].copy(), m1=m1, m2=m2))
    loop = [sides.pop(0)]
    while sides:
        end = loop[-1]["R"][-1]
        k = min(range(len(sides)), key=lambda i: min(np.linalg.norm(sides[i]["R"][0] - end), np.linalg.norm(sides[i]["R"][-1] - end)))
        s = sides.pop(k)
        if np.linalg.norm(s["R"][-1] - end) < np.linalg.norm(s["R"][0] - end):
            for key in ("R", "m1", "m2"):
                s[key] = s[key][::-1].copy()
        loop.append(s)
    for k, s in enumerate(loop):
        prev, nxt = loop[(k - 1) % 3], loop[(k + 1) % 3]
        b1s, b2s = [], []
        for m1v, m2v, neigh in ((s["m1"][0], s["m2"][0], split(prev["R"])[1][::-1]), (s["m1"][-1], s["m2"][-1], split(nxt["R"])[0])):
            r0, r1, r2 = neigh[:3]
            b1 = np.dot(r1 - r0, m1v) * 5 / np.dot(m1v, m1v)
            b2 = np.dot((r2 - 2 * r1 + r0) * 20 - b1 * b1 * m2v, m1v) / np.dot(m1v, m1v)
            b1s.append(b1); b2s.append(b2)
        s["b1"], s["b2"] = float(np.mean(b1s)), float(np.mean(b2s))
        s["rows"] = []
        for half in (0, 1):
            R, d1, d2 = split(s["R"])[half], split(s["m1"])[half], split(s["m2"])[half]
            r1 = R + s["b1"] * d1 / 5.0
            s["rows"].append([R, r1, 2 * r1 - R + (s["b1"] ** 2 * d2 + s["b2"] * d1) / 20.0])
    return loop


def solve(loop, profile, w_g1=1e5, w_rows=(1e6, 1e6, 1e5), w_c2=1e2, w_fair=1.0, c1=-1.0):
    idx = lambda k, i, j: k * 36 + i * 6 + j
    Ar, Br = [], []

    def eq(cs, rhs, w):
        if w <= 0:
            return
        a = np.zeros(108)
        for c, v in cs:
            a[c] += v
        Ar.append(a * w); Br.append(np.asarray(rhs, float) * w)

    Z = np.zeros(3)
    for k in range(3):
        km, kn = (k - 1) % 3, (k + 1) % 3
        for r in range(3):
            for i in range(6):
                eq([(idx(k, i, r), 1)], loop[k]["rows"][0][r][i], w_rows[r])
            for j in range(6):
                eq([(idx(k, r, j), 1)], loop[km]["rows"][1][r][::-1][j], w_rows[r])
        for t in range(6):
            eq([(idx(k, 5, t), 1), (idx(kn, t, 5), -1)], Z, 1e6)
            cs = [(idx(k, 5, t), 1), (idx(k, 4, t), -1), (idx(kn, t, 4), -1), (idx(kn, t, 5), 1)]
            if t > 0:
                f = c1 * t / 5.0
                cs += [(idx(k, 5, t), -f), (idx(k, 5, t - 1), f)]
            eq(cs, Z, w_g1 * profile(t))
            eq([(idx(k, 5, t), 1), (idx(k, 4, t), -2), (idx(k, 3, t), 1), (idx(kn, t, 5), -1), (idx(kn, t, 4), 2), (idx(kn, t, 3), -1)],
               Z, w_c2 * (1 - t / 5.0))
        for i in range(6):
            for j in range(6):
                if 0 < i < 5:
                    eq([(idx(k, i - 1, j), 1), (idx(k, i, j), -2), (idx(k, i + 1, j), 1)], Z, w_fair)
                if 0 < j < 5:
                    eq([(idx(k, i, j - 1), 1), (idx(k, i, j), -2), (idx(k, i, j + 1), 1)], Z, w_fair)
                if i < 5 and j < 5:
                    eq([(idx(k, i, j), 1), (idx(k, i + 1, j), -1), (idx(k, i, j + 1), -1), (idx(k, i + 1, j + 1), 1)], Z, w_fair)
    X, *_ = np.linalg.lstsq(np.array(Ar), np.array(Br), rcond=None)
    return X.reshape(3, 36, 3)


def measure(exe, loop, quads, path="/tmp/quads.txt"):
    with open(path, "w") as f:
        for k in range(3):
            km = (k - 1) % 3
            f.write(f"{k} V0 {loop[k]['b']} {loop[k]['edge']}\n")
            f.write(f"{k} U0 {loop[km]['b']} {loop[km]['edge']}\n")
        for q in quads:
            for p in q:
                f.write(f"{float(p[0])!r} {float(p[1])!r} {float(p[2])!r}\n")
    return subprocess.run([exe, "measure", path], capture_output=True, text=True, check=True).stdout.strip()


if __name__ == "__main__":
    exe = sys.argv[1]
    loop = build_loop(load_blends(exe))
    profiles = {
        "flat": lambda t: 1.0,
        "linear t/5": lambda t: t / 5.0,
        "quadratic": lambda t: (t / 5.0) ** 2,
        "t>=3 only": lambda t: 1.0 if t >= 3 else 0.0,
        "t>=4 only": lambda t: 1.0 if t >= 4 else 0.0,
    }
    for name, prof in profiles.items():
        for wg in (1e3, 1e5):
            print(f"{name:12s} w_g1={wg:.0e}  ", measure(exe, loop, solve(loop, prof, wg)))
