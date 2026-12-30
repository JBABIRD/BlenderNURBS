# SPDX-License-Identifier: GPL-3.0-or-later
"""Pick B-Side on made-up parts with a known answer (dev/bside_parts.py): each as built, with faces turned over, and with gaps, clicked on every
surface of both sides: hits and misses in numbers.

    python dev/run_checks.py --script dev/stress_bside.py          (--mm)"""
import os
import sys
import time

import bpy

sys.path.insert(0, os.path.join(TREE, "dev"))
import bside_parts as bp          # noqa: E402

bs = sys.modules[M + ".bside"]
k = 0.001 / bpy.context.scene.unit_settings.scale_length
only = [w for w in os.environ.get("STRESS_ONLY", "").split(",") if w]
clicks = right = 0
for name, part in bp.parts().items():
    if only and not any(w in name for w in only):
        continue
    for how, p in (("", part), (" turned", bp.turned_over(part)), (" gaps", bp.moved(bp.turned_over(part, seed=3), 0.03))):
        want, g = bp.make(root, bpy, p, name + how, k)
        t = time.time()
        bad, texts = {}, set()
        for side in "AB":
            for n in [n for n, s in want.items() if s == side]:
                r, w = bs.find(bpy.context, bpy.data.objects[n])
                clicks += 1
                miss = {x for x, s in want.items() if s == side} - set(r.picked)
                wrong = {x for x in r.picked if want[x] != side}
                rim = {x for x, s in want.items() if s == "R"} ^ set(r.rim)
                if r.problem or miss or wrong or rim or r.joined or r.unsure or r.unclear:
                    bad.setdefault((r.problem, tuple(sorted(miss))[:4], tuple(sorted(wrong))[:4], tuple(sorted(rim))[:4], len(r.joined), r.unsure, len(r.unclear)), []).append(n)
                else:
                    right += 1
                if w:
                    texts.add("%.2f (%.2f to %.2f)" % (w.thickness, *w.range))
        print("ok  " if not bad else "FAIL", name + how, len(want), "faces,", round(time.time() - t, 2), "s", texts)
        for key, ns in list(bad.items())[:4]:
            print("       problem %r, missing %s, wrong %s, rim differs %s, joined %d, unsure %s, unclear %d" % key, "from", len(ns), "clicks, first", ns[0])
        for n in list(want) + ([g.name] if g else []):
            ob = bpy.data.objects[n]
            d = root.display_child(ob) if n in want else None
            for o in (d, ob):
                if o is not None:
                    bpy.data.objects.remove(o)


def two(name, a, b, together):
    """Two parts that touch, in groups of their own or in one: a click picks from its own part only."""
    global clicks, right
    wa, ga = bp.make(root, bpy, bp.turned_over(a), name + " first", k)
    wb, gb = bp.make(root, bpy, bp.turned_over(b, seed=5), name + " second", k)
    if together:
        for n in wb:
            bpy.data.objects[n].parent = ga
    bad = []
    for want in (wa, wb):
        for side in "AB":
            for n in [n for n, s in want.items() if s == side]:
                r, _w = bs.find(bpy.context, bpy.data.objects[n])
                clicks += 1
                if set(r.picked) == {x for x, s in want.items() if s == side} and set(r.rim) == {x for x, s in want.items() if s == "R"}:
                    right += 1
                else:
                    bad.append((n, r.problem, len(r.picked), len(r.other), len(r.rim)))
    print("ok  " if not bad else "FAIL", name, "in one group" if together else "in two groups", len(wa) + len(wb), "faces", len(bad), bad[:4])
    for n in [*wa, *wb, ga.name, gb.name]:
        ob = bpy.data.objects[n]
        for o in (root.display_child(ob) if n in wa or n in wb else None, ob):
            if o is not None:
                bpy.data.objects.remove(o)


if not only:
    sheet = bp.swept([("A", (0, 0), (150, 0)), ("R", (150, 0), (150, 2)), ("B", (150, 2), (0, 2)), ("R", (0, 2), (0, 0))], 90.0)
    for together in (False, True):
        two("sheets of one size", sheet, bp.placed(sheet, (0, 0, 2.0)), together)
        two("sheets, one side in line", sheet, bp.placed(sheet, (40, 0, 2.0)), together)
        two("trays, one on the other", bp.tray(ribs=2), bp.placed(bp.tray(ribs=3), (0, 0, 30.0)), together)
        two("tray on a sheet", bp.placed(sheet, (0, 0, -2.0)), bp.tray(size=(150.0, 90.0), bosses=[(60, 40)]), together)
        two("flange against a tray", bp.placed(bp.tray(), (82.5, 0, -10.0)), bp.flanged(), together)
print(right, "of", clicks, "clicks right")
for x, y, z in ((100, 80, 30), (60, 60, 60), (200, 40, 40)):
    want, g = bp.make(root, bpy, bp.block(x, y, z), "block", k)
    rs = [bs.find(bpy.context, bpy.data.objects[n])[0] for n in want]
    print("ok  " if all(r.problem and not r.picked for r in rs) else "FAIL", "solid block", x, y, z, {r.problem for r in rs})
    for o in [*[root.display_child(bpy.data.objects[n]) for n in want], *[bpy.data.objects[n] for n in want], g]:
        bpy.data.objects.remove(o)
