# SPDX-License-Identifier: GPL-3.0-or-later
"""Freeform Blend with Chain Select on trim edges, by mouse (simulated input): Pick > Edge clicks on one trim edge and one natural edge while the
tool waits, Chain Select off and on again and a new continuity in the options window, undo, Esc while it waits:

    python dev/run_checks.py --events dev/events_freeform_chain.py"""
import json
import math

import bpy


def steps():
    import sys
    import numpy as np
    from mathutils import Quaternion, Vector
    vm, te, ed, ce, trimtool = (sys.modules[M + "." + n] for n in ("viewmath", "trimedge", "edges", "curveedit", "trimtool"))
    sc, win = root.sc, bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    k = 0.001 / bpy.context.scene.unit_settings.scale_length
    ok = lambda good, what, *more: print("ok  " if good else "FAIL", what, *more)

    def sheet(name, f, y0, hole=None):
        g = np.linspace(0, 1, 4)
        inv = np.linalg.inv(np.array([[math.comb(3, i) * t ** i * (1 - t) ** (3 - i) for i in range(4)] for t in g]))
        C = np.einsum("ia,jb,abd->ijd", inv, inv, np.array([[f(u, y0 + 100 * v) for v in g] for u in g], float)) * k
        kn = [0.0] * 4 + [1.0] * 4
        o = root.create_cage(name, (3, 3, kn, kn, 4, 4, [tuple(map(float, q)) for q in C.reshape(-1, 3)], None), [bpy.context.scene.collection])
        if hole:
            o["sc_trim"] = json.dumps({"loops": [[list(map(float, q)) for q in hole]]})
        root.rebuild_display(o)

    def send(kind, value, m):
        win.event_simulate(type=kind, value=value, x=region.x + int(round(m[0])), y=region.y + int(round(m[1])))

    def click(p):
        m = vm.location_3d_to_region_2d(region, region.data, Vector(p))
        send('MOUSEMOVE', 'NOTHING', m)
        yield 0.08
        send('LEFTMOUSE', 'PRESS', m)
        yield 0.05
        send('LEFTMOUSE', 'RELEASE', m)
        yield 0.3

    def key(kind):
        for v in ('PRESS', 'RELEASE'):
            send(kind, v, (300, 300))
            yield 0.1
        yield 0.3

    def ui(op, *a, **kw):
        with bpy.context.temp_override(window=win, area=area, region=region):
            return op(*a, **kw)

    def blends():
        return [o for o in bpy.data.objects if "sc_sblend" in o]

    def joint(obs):
        """(gap mm, angle degrees) where the two blends' ends along U lie nearest."""
        best = None
        S = [root.surface_tuple(o, world=True) for o in obs]
        E = [[sc.surface_eval(T, [(T[2][0] if e == 0 else T[2][-1], float(v)) for v in np.linspace(T[3][0], T[3][-1], 21)]) for e in (0, 1)] for T in S]
        for P, n in E[0]:
            for Q, m in E[1]:
                d = float(np.abs(np.array(P) - np.array(Q)).max()) / k
                a = math.degrees(math.asin(min(1.0, float(np.linalg.norm(np.cross(n, m), axis=1).max()))))
                best = min(best or (1e9, 0), (d, a))
        return best
    t = np.linspace(0, 1, 160)
    cut = lambda y: (y - 100) / 100
    edge = lambda y: 0.6 + 0.05 * math.sin(y / 40)                      # (one wave over both sheets)
    dome = lambda u, y: (200 * u, y, 60 * u * (1 - u) + 0.0008 * y * y)
    for i in (0, 1):
        sheet(f"A{i}", dome, 100 * i, [(0, 0)] + [(edge(100 * i + 100 * x), x) for x in t] + [(0, 1)])
        sheet(f"B{i}", lambda u, y: (200 + 60 * u, y, 60 - 10 * u + 0.0005 * y * y), 100 * i)
    del cut
    rv = region.data
    rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = 'ORTHO', Quaternion((1, 0, 0, 0)), Vector((130, 100, 20)) * k, 400 * k
    yield 0.6
    trims = {n: next(e for e, uv in te.stretches(bpy.data.objects[n]) if te.is_trim(e) and len(uv) > 20) for n in ("A0", "A1")}
    spot = {n: te.points(n, e, 11)[4] for n, e in (*trims.items(), ("B0", "U0"), ("B1", "U0"))}
    ops = bpy.context.window_manager.operators

    def start(**kw):
        for o in bpy.context.view_layer.objects:
            o.select_set(False)
        root.remember_selection(bpy.context.view_layer)
        ed.set_picked(bpy.context.scene, [])
        bpy.context.scene.surfcore_pick_mode = "EDGE"
        ui(bpy.ops.ed.undo_push, message="before")
        ui(bpy.ops.surfcore.blend_surface, 'INVOKE_DEFAULT', **kw)
        yield 0.3
    yield from start(chain_select=True)
    yield from click(spot["A0"])
    ok(ed.picked(bpy.context.scene) == [("A0", trims["A0"])] and not blends(), "a click on a trim edge picks it, the tool waits", ed.picked(bpy.context.scene))
    yield from key('ESC')
    ok(not blends(), "Esc while it waits: nothing built")
    yield from start(chain_select=True)
    yield from click(spot["A0"])
    yield from click(spot["B1"])                                        # (the other pair's edge: the runs count)
    if not blends():
        yield from key('RET')
    yield 0.6
    b = blends()
    j = joint(b) if len(b) == 2 else None
    ok(j and j[0] < 1e-6 and j[1] < 0.1, "one click on each side: two blends along the wave, meeting tangent", len(b), j)
    pairs = sorted((json.loads(o["sc_sblend"])["a"], json.loads(o["sc_sblend"])["b"]) for o in b)
    ok(pairs == [("A0", "B0"), ("A1", "B1")], "   paired side by side", pairs)
    for prop, value, n in (("continuity_a", "G2", 2), ("tangent_a", 1.4, 2), ("chain_select", False, 1), ("chain_select", True, 2)):
        setattr(ops[-1], prop, value)
        r = ui(bpy.ops.ed.undo_redo, 'EXEC_DEFAULT', True)
        yield 0.5
        b = blends()
        j = joint(b) if len(b) == 2 else None
        ok(len(b) == n and (n == 1 or j[0] < 1e-6 and j[1] < 0.1), f"options window, {prop} {value}: {n} blend(s)", r, len(b), j)
    before = [list(o["sc_cv"]) for o in sorted(blends(), key=lambda o: json.loads(o["sc_sblend"])["a"])]
    ui(bpy.ops.ed.undo)
    yield 0.5
    ok(not blends(), "one undo takes both blends away", len(blends()))
    ui(bpy.ops.ed.redo)
    yield 0.5
    after = [list(o["sc_cv"]) for o in sorted(blends(), key=lambda o: json.loads(o["sc_sblend"])["a"])]
    ok(after == before, "redo brings them back unchanged", len(after))
