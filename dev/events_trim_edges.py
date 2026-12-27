# SPDX-License-Identifier: GPL-3.0-or-later
"""Edges of trimmed surfaces picked with the mouse (simulated input): Pick > Edge on a wave cut, a round hole, a natural edge that is left
and one that is cut away; clicks while a tool waits, Shift+click, empty clicks; the tools that take edges run from their picks; the yellow
highlight is looked for in the drawn picture, along the whole edge and nowhere else:

    python dev/run_checks.py --events dev/events_trim_edges.py   (SHOT=folder keeps pictures)"""
import json
import math
import os
import tempfile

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
    folder = os.environ.get("SHOT") or tempfile.mkdtemp(prefix="sc_te_")
    ob = lambda n: bpy.data.objects[n]
    picked = lambda: ed.picked(bpy.context.scene)                       # (an undo replaces the scene)

    def sheet(name, f, holes=()):
        """A bicubic surface through f(u, v) (mm); holes: loops in (u, v) cut out, or one outer loop first."""
        g = np.linspace(0, 1, 4)
        inv = np.linalg.inv(np.array([[math.comb(3, i) * t ** i * (1 - t) ** (3 - i) for i in range(4)] for t in g]))
        C = np.einsum("ia,jb,abd->ijd", inv, inv, np.array([[f(u, v) for v in g] for u in g], float)) * k
        kn = [0.0] * 4 + [1.0] * 4
        o = root.create_cage(name, (3, 3, kn, kn, 4, 4, [tuple(map(float, q)) for q in C.reshape(-1, 3)], None), [bpy.context.scene.collection])
        if holes:
            o["sc_trim"] = json.dumps({"loops": [[list(map(float, q)) for q in lp] for lp in holes]})
        root.rebuild_display(o)
        return o

    def send(kind, value, m, **mods):
        win.event_simulate(type=kind, value=value, x=region.x + int(round(m[0])), y=region.y + int(round(m[1])), **mods)

    def spot(p):
        return vm.location_3d_to_region_2d(region, region.data, Vector(p)) if len(p) == 3 else Vector(p)

    def click(p, **mods):
        m = spot(p)
        send('MOUSEMOVE', 'NOTHING', m, **mods)
        yield 0.08
        send('LEFTMOUSE', 'PRESS', m, **mods)
        yield 0.05
        send('LEFTMOUSE', 'RELEASE', m, **mods)
        yield 0.3

    def key(kind):
        send(kind, 'PRESS', (300, 300))
        yield 0.05
        send(kind, 'RELEASE', (300, 300))
        yield 0.3

    def yellow():
        """Where a picture of the view is yellow."""
        path = os.path.join(folder, "highlight.png")
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.screen.screenshot_area(filepath=path)
        im = bpy.data.images.load(path)
        A = np.empty(im.size[0] * im.size[1] * 4, np.float32)
        im.pixels.foreach_get(A)
        A = A.reshape(im.size[1], im.size[0], 4)
        bpy.data.images.remove(im)
        return (A[..., 0] > 0.85) & (A[..., 1] > 0.6) & (A[..., 1] < 0.95) & (A[..., 2] < 0.4)

    def highlight(n, e, before):
        """(the share of the edge's points with yellow at them, yellow pixels far from the edge); before: where it was yellow without a pick."""
        now = yellow()
        P = np.array([spot(p) for p in te.points(n, e, 101)]) + (region.x - area.x, region.y - area.y)
        on = [now[max(int(y) - 3, 0):int(y) + 4, max(int(x) - 3, 0):int(x) + 4].any() for x, y in P]
        ys, xs = np.nonzero(now & ~before)
        far = sum(1 for x, y in zip(xs, ys) if np.abs(P - (x, y)).max(axis=1).min() > 25) if len(xs) < 20000 else -1
        return float(np.mean(on)), far

    def mid(n, e, i=5):
        return te.points(n, e, 11)[i]

    dome = (lambda u, v: (200 * u, 200 * v, 60 * u * (1 - u) + 40 * v * v - 25 * u * v))
    t = np.linspace(0, 1, 160)
    wave = [(0.6 + 0.06 * math.sin(5 * x) + 0.05 * x, x) for x in t]
    ring = [(0.3 + 0.13 * math.cos(2 * math.pi * x), 0.5 + 0.13 * math.sin(2 * math.pi * x)) for x in t[:-1]]
    sheet("dome", dome, [[(0, 0)] + wave + [(0, 1)], ring[::-1]])
    sheet("side", lambda u, v: (210 + 60 * u, 200 * v, 60 - 10 * u))
    sheet("flat", lambda u, v: (100 * u, 220 + 100 * v, 20), [[(0, 0), (1, 0), (1, 1), (0, 1)], ring[::-1]])
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.surfcore.pick_mode('INVOKE_DEFAULT', mode="EDGE")
    S = root.surface_tuple(ob("dome"), world=True)
    names = te.edges_of(ob("dome"))
    cut = next(e for e, uv in te.stretches(ob("dome")) if te.is_trim(e) and len(uv) > 20 and max(q[0] for q in uv) > 0.55)
    hole = next(e for e, uv in te.stretches(ob("dome")) if te.is_trim(e) and len(uv) > 20 and max(q[0] for q in uv) < 0.5)
    disc = next(e for e, uv in te.stretches(ob("flat")) if te.is_trim(e) and len(uv) > 20)
    gone = Vector(sc.surface_eval(S, [(1.0, 0.5)])[0][0])
    views = {"perspective": ('PERSP', Quaternion((0.85, 0.42, 0.12, 0.28)).normalized()), "top": ('ORTHO', Quaternion((1, 0, 0, 0)))}
    yield 0.8
    for what, (kind, q) in views.items():
        rv = region.data
        rv.view_perspective, rv.view_rotation, rv.view_location, rv.view_distance = kind, q, Vector((130, 100, 20)) * k, 480 * k
        yield 0.6
        ed.set_picked(bpy.context.scene, [])
        yield 0.3
        before = yellow()
        for n, e, lab in (("dome", cut, "the wave cut"), ("dome", hole, "the round hole"), ("dome", "U0", "the natural edge that is left"),
                          ("dome", next(x for x in names if te.is_trim(x) and x not in (cut, hole)), "a part of a natural edge"), ("side", "U1", "a natural edge")):
            yield from click(mid(n, e, 4))
            got = picked()
            yield 0.2
            seen, far = highlight(n, e, before)
            if os.environ.get("SHOT"):
                os.replace(os.path.join(folder, "highlight.png"), os.path.join(folder, f"{what}_{lab.replace(' ', '_')}.png"))
            ok(got == [(n, e)], f"{what}: a click on {lab} picks it alone", got)
            ok(seen > 0.95 and far == 0, f"   drawn yellow along all of it, nowhere else: {100 * seen:.0f} %, {far} pixels elsewhere")
        yield from click(gone)
        ok(picked() == [], f"{what}: a click where the edge was cut away picks nothing", picked())

    def run(tool, *spots, enter=True, **mods):
        """The tool started from its button's operator, the spots clicked while it waits; the new surfaces."""
        have = {o.name for o in bpy.data.objects}
        for o in bpy.context.view_layer.objects:
            o.select_set(False)
        root.remember_selection(bpy.context.view_layer)
        ed.set_picked(bpy.context.scene, [])
        bpy.context.scene.surfcore_pick_mode = "EDGE"
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.ed.undo_push(message="test")
            getattr(bpy.ops.surfcore, tool)('INVOKE_DEFAULT')
        yield 0.3
        for s in spots:
            if isinstance(s, str):
                bpy.context.scene.surfcore_pick_mode = s
                continue
            yield from click(s)
        if enter:
            yield from key('RET')
        yield 0.5
        run.made = [o for o in bpy.data.objects if o.name not in have and root.is_surface(o)]
        run.names = [o.name for o in run.made]

    def undo():
        for n in range(6):
            if not any(n in bpy.data.objects for n in run.names):
                break
            send('Z', 'PRESS', (300, 300), ctrl=True)
            yield 0.05
            send('Z', 'RELEASE', (300, 300), ctrl=True)
            yield 0.4
        ok(not any(n in bpy.data.objects for n in run.names), "   Ctrl+Z takes it back", run.names)

    def sheets(names):
        return sum(root.is_surface(o) for o in bpy.data.objects if o.name not in names)

    empty = (region.width * 0.5, 40)
    # (set_planar: the hole's edge is about 1.9 degrees out of flat, Alias and Surfcore since v0.478.0 refuse above 1: alias_check/SET_PLANAR_2027.md)
    for tool, count, spots in (("accelerated_surface", 1, (mid("dome", cut),)), ("accelerated_surface", 2, (mid("dome", cut), empty, mid("dome", hole))),
                               ("fillet_flange", 2, (mid("dome", cut),)), ("tube_flange", 2, (mid("dome", hole),)),
                               ("set_planar", 0, (mid("dome", hole),)), ("set_planar", 1, (mid("flat", disc),)), ("bevel", 5, (mid("dome", hole),)),
                               ("skin", 1, (mid("dome", cut), mid("side", "U0"))),
                               ("blend_surface", 1, (mid("dome", cut), mid("side", "U0")))):
        yield from run(tool, *spots, enter=tool != "blend_surface")
        ok(len(run.made) == count, f"{tool} from {len(spots)} click(s): {count} surface(s)", run.names, picked())
        if os.environ.get("SHOT"):
            with bpy.context.temp_override(window=win, area=area, region=region):
                bpy.ops.screen.screenshot_area(filepath=os.path.join(folder, f"tool_{tool}.png"))
        yield from undo()
    sheet("wall", lambda u, v: (150, 200 * v, -40 + 140 * u))
    yield 0.4
    yield from run("symmetric_fillet_line", mid("dome", cut), "OBJECT", Vector((150, 20, 95)) * k)
    ok(len(run.made) == 1 and picked() == [], "symmetric_fillet_line: the edge, then the wall picked as an object, Enter: 1 surface", run.names, picked())
    yield from undo()
    # edges and curves in either order, while the tool waits and before it starts; an option changed after that
    se = sys.modules[M + ".surfedit"]
    L = [(0.6, float(x)) for x in np.linspace(0, 1, 30)]
    line = se._make_cos(bpy.context, "line", sc.surface_eval(root.surface_tuple(ob("side"), world=True), L)[0], L, ob("side")).name
    on = Vector(sc.surface_eval(root.surface_tuple(ob("side"), world=True), [L[9]])[0][0])
    arc = np.linspace(0, 2 * np.pi, 60)
    ring_ = ce.new_curve(bpy.context, "ring", sc.curve_fit([((330 + 30 * math.cos(x)) * k, (100 + 30 * math.sin(x)) * k, 30 * k) for x in arc], 3, 12))
    at = Vector(sc.curve_eval(ce.world(ring_), 0.3 * ce._domain(ce.world(ring_))[1], 0)[0])
    region.data.view_location = Vector((180, 100, 20)) * k
    region.data.view_distance = 600 * k
    yield 0.4
    ops = bpy.context.window_manager.operators
    for tool, crv, n in (("accelerated_surface", on, 2), ("fillet_flange", on, 4), ("set_planar", at, 2), ("bevel", at, 10)):
        edge = mid(*(("flat", disc) if tool == "set_planar" else ("dome", hole)))
        for order in (("EDGE", edge, "OBJECT", crv), ("OBJECT", crv, "EDGE", edge)):
            yield from run(tool, *order)
            ok(len(run.made) == n, f"{tool}: {' then '.join(x.lower() for x in order if isinstance(x, str))}: both are taken", run.names)
            prop, value = {"accelerated_surface": ("u_degree", 4), "fillet_flange": ("sweep", 1.0), "set_planar": ("chain_select", False), "bevel": ("flip", True)}[tool]
            if len(run.made) == n:
                setattr(ops[-1], prop, value)
                with bpy.context.temp_override(window=win, area=area, region=region):
                    bpy.ops.ed.undo_redo('EXEC_DEFAULT', True)
                yield 0.5
                ok(all(x in bpy.data.objects for x in run.names) and sum(root.is_surface(o) for o in bpy.data.objects) - len(run.names) == sheets(run.names),
                   "   an option changed: rebuilt from both", len(run.names))
            yield from undo()
    for how, n in (("replace", 1), ("ctrl", 2)):
        for o in bpy.context.view_layer.objects:
            o.select_set(False)
        root.remember_selection(bpy.context.view_layer)
        bpy.context.scene.surfcore_pick_mode = "EDGE"
        yield from click(mid("dome", hole))
        bpy.context.scene.surfcore_pick_mode = "OBJECT"
        yield from click(on, **({"ctrl": True} if how == "ctrl" else {}))
        have, sel = {o.name for o in bpy.data.objects}, [o.name for o in bpy.context.selected_objects if not o.get("sc_display")]
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.surfcore.accelerated_surface('INVOKE_DEFAULT', True)
        yield 0.6
        run.made = [o for o in bpy.data.objects if o.name not in have and root.is_surface(o)]
        run.names = [o.name for o in run.made]
        ok(sel == [line] and len(run.made) == n, f"an edge, then a curve with a {'plain' if n == 1 else 'Ctrl+'} click, then the tool: {n} surface(s)", sel, run.names)
        for o in run.made:
            bpy.data.objects.remove(o)
    # Shift+click takes a pick back while a tool waits
    region.data.view_location, region.data.view_distance = Vector((130, 100, 20)) * k, 480 * k
    yield 0.4
    yield from run("set_planar", mid("dome", hole), mid("dome", cut), enter=False)
    two = picked()
    yield from click(mid("dome", cut), shift=True)
    one = picked()
    ok(two == [("dome", hole), ("dome", cut)] and one == [("dome", hole)], "a waiting tool: a click adds an edge, Shift+click takes it back", two, one)
    yield from key('ESC')
