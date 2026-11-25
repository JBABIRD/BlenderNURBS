# SPDX-License-Identifier: Apache-2.0
"""Independent check of surfcore's IGES files.

Reads an IGES file the way a receiving CAD system would (entity 128 surfaces),
evaluates the surfaces with its own Cox-de Boor code, and measures continuity
across the MASTER v=max / SLAVE v=min edge with finite differences only.
Nothing from the Rust crate is reused, so a shared bug cannot hide here.

Usage: python3 iges_check.py file.igs [file2.igs ...]
"""
import math
import sys


def read_entities(path):
    lines = open(path, encoding="ascii").read().splitlines()
    de = [l for l in lines if l[72] == "D"]
    p = [l for l in lines if l[72] == "P"]
    entities = []
    for k in range(0, len(de), 2):
        etype = int(de[k][0:8])
        start = int(de[k][8:16])
        count = int(de[k + 1][24:32])
        label = de[k + 1][56:64].strip()
        text = "".join(l[0:64] for l in p[start - 1:start - 1 + count])
        text = text.strip().rstrip(";")
        params = [s.strip() for s in text.split(",")]
        entities.append((etype, label, params))
    return entities


def surface_from_params(params):
    v = [float(x) for x in params[1:]]
    k1, k2, m1, m2 = (int(x) for x in v[0:4])
    pos = 9
    n1, n2 = k1 + 1, k2 + 1
    ku = v[pos:pos + n1 + m1 + 1]; pos += n1 + m1 + 1
    kv = v[pos:pos + n2 + m2 + 1]; pos += n2 + m2 + 1
    w = v[pos:pos + n1 * n2]; pos += n1 * n2
    pts = v[pos:pos + 3 * n1 * n2]; pos += 3 * n1 * n2
    dom = v[pos:pos + 4]
    # IGES order: u index fastest
    W = [[w[j * n1 + i] for j in range(n2)] for i in range(n1)]
    P = [[pts[3 * (j * n1 + i):3 * (j * n1 + i) + 3] for j in range(n2)] for i in range(n1)]
    return dict(m1=m1, m2=m2, ku=ku, kv=kv, W=W, P=P, dom=dom)


def basis(i, p, t, knots):
    """Cox-de Boor, with the right end of the domain treated as closed."""
    if p == 0:
        lo, hi = knots[i], knots[i + 1]
        last = knots[-1]
        if lo <= t < hi:
            return 1.0
        if t == last and hi == last and lo < hi:
            return 1.0
        return 0.0
    a = 0.0
    d1 = knots[i + p] - knots[i]
    if d1 > 0:
        a = (t - knots[i]) / d1 * basis(i, p - 1, t, knots)
    d2 = knots[i + p + 1] - knots[i + 1]
    if d2 > 0:
        a += (knots[i + p + 1] - t) / d2 * basis(i + 1, p - 1, t, knots)
    return a


def evaluate(s, u, v):
    nu, nv = len(s["P"]), len(s["P"][0])
    bu = [basis(i, s["m1"], u, s["ku"]) for i in range(nu)]
    bv = [basis(j, s["m2"], v, s["kv"]) for j in range(nv)]
    num = [0.0, 0.0, 0.0]
    den = 0.0
    for i in range(nu):
        for j in range(nv):
            b = bu[i] * bv[j] * s["W"][i][j]
            if b:
                den += b
                for c in range(3):
                    num[c] += b * s["P"][i][j][c]
    return [x / den for x in num]


def sub(a, b): return [a[i] - b[i] for i in range(3)]
def add(a, b): return [a[i] + b[i] for i in range(3)]
def mul(a, s): return [x * s for x in a]
def dot(a, b): return sum(a[i] * b[i] for i in range(3))
def cross(a, b): return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
def norm(a): return math.sqrt(dot(a, a))


def frame_fd(s, u, v, at_vmax, h=1e-3):
    """First/second derivatives by finite differences; one-sided in v at the boundary."""
    sgn = -1.0 if at_vmax else 1.0
    f = lambda uu, k: evaluate(s, uu, v + sgn * k * h)
    hu = h if 0.0 < u < 1.0 else h  # u central where possible
    def du(k):
        ua, ub = max(0.0, u - hu), min(1.0, u + hu)
        return mul(sub(f(ub, k), f(ua, k)), 1.0 / (ub - ua))
    p0, p1, p2, p3 = (f(u, k) for k in range(4))
    sv = mul(add(add(mul(p0, -11.0 / 6), mul(p1, 3.0)), add(mul(p2, -1.5), mul(p3, 1.0 / 3))), sgn / h)
    svv = mul(add(add(mul(p0, 2.0), mul(p1, -5.0)), add(mul(p2, 4.0), mul(p3, -1.0))), 1.0 / (h * h))
    su0, su1, su2 = du(0), du(1), du(2)
    suv = mul(add(add(mul(su0, -1.5), mul(su1, 2.0)), mul(su2, -0.5)), sgn / h)
    ua, ub = max(0.0, u - hu), min(1.0, u + hu)
    if 0.0 < u < 1.0:
        suu = mul(add(sub(f(ub, 0), mul(p0, 2.0)), f(ua, 0)), 1.0 / (hu * hu))
    else:
        d = 1.0 if u == 0.0 else -1.0
        q = [evaluate(s, u + d * k * hu, v) for k in range(4)]
        suu = mul(add(add(mul(q[0], 2.0), mul(q[1], -5.0)), add(mul(q[2], 4.0), mul(q[3], -1.0))), 1.0 / (hu * hu))
    n = cross(su0, sv)
    n = mul(n, 1.0 / norm(n))
    return dict(p=p0, su=su0, sv=sv, suu=suu, suv=suv, svv=svv, n=n)


def normal_curvature(fr, d):
    E, F, G = dot(fr["su"], fr["su"]), dot(fr["su"], fr["sv"]), dot(fr["sv"], fr["sv"])
    L, M, N = dot(fr["suu"], fr["n"]), dot(fr["suv"], fr["n"]), dot(fr["svv"], fr["n"])
    r1, r2 = dot(d, fr["su"]), dot(d, fr["sv"])
    det = E * G - F * F
    a, b = (G * r1 - F * r2) / det, (E * r2 - F * r1) / det
    return (L * a * a + 2 * M * a * b + N * b * b) / (E * a * a + 2 * F * a * b + G * b * b)


def check(path):
    ents = {label: surface_from_params(params) for etype, label, params in read_entities(path) if etype == 128}
    if "MASTER" not in ents or "SLAVE" not in ents:
        print(f"{path}: no MASTER/SLAVE surfaces (skipped)")
        return
    m, s = ents["MASTER"], ents["SLAVE"]
    worst = dict(gap=0.0, angle=0.0, crel=0.0)
    for k in range(11):
        u = k / 10
        fm = frame_fd(m, u, 1.0, True)
        fs = frame_fd(s, u, 0.0, False)
        gap = norm(sub(fm["p"], fs["p"]))
        c = max(-1.0, min(1.0, dot(fm["n"], fs["n"])))
        angle = math.degrees(math.acos(abs(c)))
        edge = fm["su"]
        cross_dir = cross(fm["n"], edge)
        ka = normal_curvature(fm, cross_dir)
        kb = normal_curvature(fs, cross_dir) * (1 if c >= 0 else -1)
        crel = abs(ka - kb) / max(abs(ka), abs(kb), 1e-9)
        worst["gap"] = max(worst["gap"], gap)
        worst["angle"] = max(worst["angle"], angle)
        worst["crel"] = max(worst["crel"], crel)
    print(f"{path}: max gap {worst['gap']:.2e} mm, max normal angle {worst['angle']:.2e} deg, "
          f"max cross-curvature diff {worst['crel'] * 100:.3f}%")
    return worst


if __name__ == "__main__":
    for f in sys.argv[1:]:
        check(f)
