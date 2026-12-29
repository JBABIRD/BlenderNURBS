# SPDX-License-Identifier: GPL-3.0-or-later
"""How long a switch takes with BENCH_N (5000) surfaces in each of two versions, and what the switches cost a file that has none:

    python dev/run_checks.py --window --script dev/bench_switch.py"""
import os
import sys
import time

import bpy

sw, va, cs = (sys.modules[M + n] for n in (".switches", ".variants", ".cadshare"))
ctx, N = bpy.context, int(os.environ.get("BENCH_N", 5000))


def T(what, f, n=1):
    t = time.perf_counter()
    for _ in range(n):
        f()
    ms = (time.perf_counter() - t) / n * 1000
    print(f"{what}: {ms:.2f} ms", flush=True)
    return ms


def seen():
    return [sum(x.visible_get() for o in g.children for x in root.with_display(o)) for g in groups]


def update():
    ctx.view_layer.update()


flat = (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2)
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
groups = [cs.new_group(ctx, f"V{i}") for i in (1, 2)]
with root.displays_made_here():
    obs = root.prepare_objects([(f"s{i:05d}", None) for i in range(2 * N)])
    for i, o in enumerate(obs):
        x, y = i % N % 100, i % N // 100
        root.create_cage(o.name, flat + ([(x + a * 0.9, y + b * 0.9, i // N) for a in (0, 1) for b in (0, 1)], None), [ctx.scene.collection], o)
        root.rebuild_display(o)
        o.parent = groups[i // N]
T("first update", update)
dg = ctx.evaluated_depsgraph_get()
T("no switch in the file: an update with nothing changed", lambda: sw.updated(ctx.scene, dg, [], []), 100)
T("no switch in the file: an update after a pick", lambda: sw.updated(ctx.scene, dg, [obs[0]], []), 100)


def move():
    obs[0].location.z += 0.01
    update()


T("no switch: a surface moved", move, 5)
s = sw.create(ctx, groups)
T("update", update)
print("visible objects of V1, V2:", seen())
ids = sw.record(s)["order"]
for i in (1, 0, 1, 0):
    def go():
        sw.choose(ctx, [(s, ids[i])])
        update()
    T(f"show V{i + 1}, with the update", go)
    print("   visible:", seen())
T("with a switch: a surface moved", move, 5)
T("with a switch: update, nothing changed", lambda: sw.updated(ctx.scene, dg, [], []), 20)
area = next(a for a in ctx.window.screen.areas if a.type == 'VIEW_3D')
region = next(r for r in area.regions if r.type == 'WINDOW')
with ctx.temp_override(area=area, region=region):
    T("Alt+H and hidden again", lambda: (bpy.ops.object.hide_view_clear(select=False), update()))
print("   visible:", seen())
t = time.perf_counter()
new, n, lost = sw.new_version(ctx, groups[0])
print(f"New Version of {n} objects: {time.perf_counter() - t:.2f} s", flush=True)
T("update", update)
ctx.window_manager.surfcore_variants_panel = True
area.spaces.active.show_region_ui = True
T("redraw with the panel", lambda: bpy.ops.wm.redraw_timer(type='DRAW_WIN_SWAP', iterations=1), 5)
ctx.window_manager.surfcore_variants_panel = False
T("redraw without it", lambda: bpy.ops.wm.redraw_timer(type='DRAW_WIN_SWAP', iterations=1), 5)
