# SPDX-License-Identifier: GPL-3.0-or-later
"""Writes surfcore/tests/data_ruled.igs: IGES 118 ruled surfaces and 108 planes for the reader's tests.

    RULED1   118 between two lines, DIRFLG 0, DEVFLG 1
    RULED2   118 between two lines, DIRFLG 1 (C1's start joined to C2's end)
    RULEDARC 118 between two concentric quarter arcs (100) at z 0 and 40, DEVFLG 0
    PLANEB   108 form 1 (z = 5), bounded by a full circle r 10 about (200, 0)
    PLANET   144 on a 108 form 0 (x = 300), trimmed by a 142 whose model curve is a 102 of four lines (a square)
"""
import os

ents = []          # (type, form, status, label, params)


def add(etype, params, form=0, status="00000000", label=""):
    ents.append((etype, form, status, label, params))
    return 2 * len(ents) - 1          # DE number


dep = "00010000"
l1 = add(110, [0, 0, 0, 100, 0, 0], status=dep)
l2 = add(110, [0, 50, 20, 100, 50, 0], status=dep)
add(118, [l1, l2, 0, 1], label="RULED1")
l3 = add(110, [100, -50, 0, 0, -50, 10], status=dep)
add(118, [l1, l3, 1, 1], label="RULED2")
a1 = add(100, [0.0, 0, 0, 30, 0, 0, 30], status=dep)        # ZT, centre, start, end (counter-clockwise)
a2 = add(100, [40.0, 0, 0, 30, 0, 0, 30], status=dep)
add(118, [a1, a2, 0, 0], label="RULEDARC")
circ = add(100, [5.0, 200, 0, 210, 0, 210, 0], status=dep)
add(108, [0, 0, 1, 5, circ, 200, 0, 5, 10], form=1, label="PLANEB")
sq = [(300, 0, 0), (300, 20, 0), (300, 20, 20), (300, 0, 20)]
lines = [add(110, [*sq[k], *sq[(k + 1) % 4]], status=dep) for k in range(4)]
comp = add(102, [4] + lines, status=dep)
pl = add(108, [1, 0, 0, 300, 0, 300, 10, 10, 10], form=0, status=dep)
cos = add(142, [0, pl, 0, comp, 2], status=dep)
add(144, [pl, 1, 0, cos], label="PLANET")


def fmt(x):
    return repr(float(x)) if isinstance(x, float) else str(x)


S = ["Surfcore test: IGES 118 ruled surfaces and 108 planes"]
G = ("1H,,1H;,8Hsurfcore,14Hdata_ruled.igs,8Hsurfcore,3H0.1,32,38,6,308,15,8Hsurfcore,1.0,2,2HMM,1,1.0,"
     "15H20261215.120000,1.0E-6,1000.0,8Hsurfcore,8Hsurfcore,11,0,15H20261215.120000;")
D, P = [], []
for i, (etype, form, status, label, params) in enumerate(ents):
    de = 2 * i + 1
    text = ",".join([str(etype)] + [fmt(x) for x in params]) + ";"
    chunks = []
    while text:
        cut = 64
        if len(text) > cut:
            cut = text.rfind(",", 0, 64) + 1
        chunks.append(text[:cut])
        text = text[cut:]
    start = len(P) + 1
    for c in chunks:
        P.append(f"{c:<64}{de:>8}P{len(P) + 1:>7}")
    D.append(f"{etype:>8}{start:>8}{0:>8}{0:>8}{0:>8}{0:>8}{0:>8}{0:>8}{status:>8}D{de:>7}")
    D.append(f"{etype:>8}{0:>8}{0:>8}{len(chunks):>8}{form:>8}{'':>8}{'':>8}{label:>8}{0:>8}D{de + 1:>7}")
Gl = [G[k:k + 72] for k in range(0, len(G), 72)]
out = [f"{s:<72}S{k + 1:>7}" for k, s in enumerate(S)] + [f"{g:<72}G{k + 1:>7}" for k, g in enumerate(Gl)] + D + P
out.append(f"S{len(S):>7}G{len(Gl):>7}D{len(D):>7}P{len(P):>7}{'':>40}T{1:>7}")
path = os.path.join(os.path.dirname(__file__), "..", "surfcore", "tests", "data_ruled.igs")
with open(path, "w", newline="\n") as f:
    f.write("\n".join(out) + "\n")
print(path, len(ents), "entities")
