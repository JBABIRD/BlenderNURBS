# SPDX-License-Identifier: Apache-2.0
"""Write a test engineering part as IGES: a U-shaped tray (thin wall, 3 mm) with
tangent fillets, sharp rims, trimmed end caps and a round hole in the inner floor.
B side (inside): floor, two fillets, two walls. A side (outside): the same, offset 3 mm.
Expected Pick Chain from the inner floor (G0 + G1): exactly the 5 B-side faces."""
import math, sys

L = 200.0
S2 = math.sqrt(0.5)

def fmt(x):
    if isinstance(x, str):
        return f"{len(x)}H{x}"
    if isinstance(x, int):
        return str(x)
    return repr(float(x)).replace("e", "E")

class Writer:
    def __init__(self):
        self.ents = []   # (type, params, form, label, subordinate)
    def add(self, etype, params, form=0, label="", sub=False):
        self.ents.append([etype, params, form, label, sub])
        return 2 * len(self.ents) - 1          # DE pointer
    def plane(self, p00, p10, p01, p11, label="", sub=False):
        pts = [p00, p10, p01, p11]             # u fastest: (0,0),(1,0),(0,1),(1,1)
        par = [1, 1, 1, 1, 0, 0, 1, 0, 0, 0.0, 0.0, 1.0, 1.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0]
        for p in pts: par += list(p)
        par += [0.0, 1.0, 0.0, 1.0]
        return self.add(128, par, 0, label, sub)
    def fillet(self, c, r, a0, a1, label=""):
        # quarter circle in XZ (centre c=(cx,cz)) from angle a0 to a1, extruded along y 0..L; u = arc, v = y
        am = 0.5 * (a0 + a1); h = (a1 - a0) / 2
        p0 = (c[0] + r * math.cos(a0), c[1] + r * math.sin(a0))
        p2 = (c[0] + r * math.cos(a1), c[1] + r * math.sin(a1))
        d = r / math.cos(h)
        p1 = (c[0] + d * math.cos(am), c[1] + d * math.sin(am))
        w = [1.0, math.cos(h), 1.0]
        par = [2, 1, 2, 1, 0, 0, 0, 0, 0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 0.0, 0.0, 1.0, 1.0]
        par += w + w
        for y in (0.0, L):
            for q in (p0, p1, p2):
                par += [q[0], y, q[1]]
        par += [0.0, 1.0, 0.0, 1.0]
        return self.add(128, par, 0, label)
    def pcurve(self, uv):
        n = len(uv)
        par = [n - 1, 1, 1, 0, 0, 1, 0.0, 0.0] + [float(k) for k in range(1, n - 1)] + [float(n - 1)] * 2
        par += [1.0] * n
        for u, v in uv: par += [u, v, 0.0]
        par += [0.0, float(n - 1), 0.0, 0.0, 1.0]
        return self.add(126, par, 0, "", True)
    def trimmed(self, srf, outer_uv, holes_uv, label):
        def cos(uv):
            pc = self.pcurve(uv)
            return self.add(142, [1, srf, pc, 0, 1], 0, "", True)
        o = cos(outer_uv)
        hs = [cos(h) for h in holes_uv]
        return self.add(144, [srf, 1, len(hs), o] + hs, 0, label)
    def text(self):
        S = ["Surfcore test part: U-shaped tray, B side = inside".ljust(72) + "S      1"]
        g = ",".join(["1H,", "1H;", "4Htray", "8Htray.igs", "8Hsurfcore", "8Hsurfcore", "32", "38", "6", "308", "15",
                      "4Htray", "1.0", "2", "2HMM", "1", "0.01", "15H20261108.120000", "0.001", "1000.0",
                      "8Hsurfcore", "8Hsurfcore", "11", "0", "15H20261108.120000"]) + ";"
        G = [g[i:i + 72].ljust(72) + f"G{k + 1:7d}" for k, i in enumerate(range(0, len(g), 72))]
        D, P = [], []
        pline = 1
        for k, (et, par, form, label, sub) in enumerate(self.ents):
            de = 2 * k + 1
            txt = ",".join(fmt(x) for x in [et] + par) + ";"
            chunks = []
            cur = ""
            for tok in txt.replace(";", ",;").split(","):
                piece = (tok if tok == ";" else tok + ",")
                if len(cur) + len(piece) > 64:
                    chunks.append(cur); cur = ""
                cur += piece
            chunks.append(cur)
            chunks = [c.replace(",;", ";") for c in chunks]
            chunks[-1] = chunks[-1] if chunks[-1].endswith(";") else chunks[-1]
            n = len(chunks)
            status = "00010001" if sub else "00000001" if et != 144 and et != 128 else "00000000"
            if et == 128 and sub: status = "00010000"
            D.append(f"{et:8d}{pline:8d}{0:8d}{1:8d}{0:8d}{0:8d}{0:8d}{0:8d}{status:>8}D{de:7d}")
            D.append(f"{et:8d}{0:8d}{0:8d}{n:8d}{form:8d}{'':8}{'':8}{label[:8]:>8}{0:8d}D{de + 1:7d}")
            for c in chunks:
                P.append(f"{c:<64}{de:8d}P{pline:7d}")
                pline += 1
        T = f"S{len(S):7d}G{len(G):7d}D{len(D):7d}P{len(P):7d}".ljust(72) + "T      1"
        return "\n".join(S + G + D + P + [T]) + "\n"

def arc_pts(c, r, a0, a1, n=24):
    return [(c[0] + r * math.cos(a0 + (a1 - a0) * k / n), c[1] + r * math.sin(a0 + (a1 - a0) * k / n)) for k in range(n + 1)]

w = Writer()
# B side (inside): floor z=0 (x -50..50) with a hole, fillets r=10, walls x=+-60 up to z=60
fB = w.plane((-50, 0, 0), (50, 0, 0), (-50, L, 0), (50, L, 0), sub=True)
outer = [(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)]
hole = [(0.5 + 15 / 100 * math.cos(2 * math.pi * k / 48), 0.5 + 15 / L * math.sin(2 * math.pi * k / 48)) for k in range(49)]
w.trimmed(fB, outer, [hole], "B_floor")
w.fillet((50, 10), 10, -math.pi / 2, 0, "B_filR")
w.fillet((-50, 10), 10, math.pi, 3 * math.pi / 2, "B_filL")
w.plane((60, 0, 10), (60, 0, 60), (60, L, 10), (60, L, 60), "B_wallR")
w.plane((-60, 0, 60), (-60, 0, 10), (-60, L, 60), (-60, L, 10), "B_wallL")
# A side (outside), 3 mm thick
w.plane((-50, 0, -3), (50, 0, -3), (-50, L, -3), (50, L, -3), "A_floor")
w.fillet((50, 10), 13, -math.pi / 2, 0, "A_filR")
w.fillet((-50, 10), 13, math.pi, 3 * math.pi / 2, "A_filL")
w.plane((63, 0, 10), (63, 0, 60), (63, L, 10), (63, L, 60), "A_wallR")
w.plane((-63, 0, 60), (-63, 0, 10), (-63, L, 60), (-63, L, 10), "A_wallL")
# rims (sharp edges to both sides)
w.plane((60, 0, 60), (63, 0, 60), (60, L, 60), (63, L, 60), "rimR")
w.plane((-63, 0, 60), (-60, 0, 60), (-63, L, 60), (-60, L, 60), "rimL")
# end caps: planes in XZ trimmed by the U profile
prof = [(-60, 60), (-60, 10)] + arc_pts((-50, 10), 10, math.pi, 1.5 * math.pi)[1:] + [(50, 0)] + \
       arc_pts((50, 10), 10, -0.5 * math.pi, 0)[1:] + [(60, 60), (63, 60), (63, 10)] + \
       arc_pts((50, 10), 13, 0, -0.5 * math.pi)[1:] + [(-50, -3)] + arc_pts((-50, 10), 13, 1.5 * math.pi, math.pi)[1:] + \
       [(-63, 60), (-60, 60)]
X0, X1, Z0, Z1 = -70.0, 70.0, -10.0, 70.0
uvp = [((x - X0) / (X1 - X0), (z - Z0) / (Z1 - Z0)) for x, z in prof]
for y, name in ((0.0, "cap0"), (L, "capL")):
    srf = w.plane((X0, y, Z0), (X1, y, Z0), (X0, y, Z1), (X1, y, Z1), sub=True)
    w.trimmed(srf, uvp, [], name)
open(sys.argv[1], "w").write(w.text())
print("wrote", sys.argv[1], len(w.ents), "entities")
