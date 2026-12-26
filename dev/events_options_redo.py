# SPDX-License-Identifier: GPL-3.0-or-later
"""Tools compared with Alias on 2026-12-26, started from the UI on picked objects; then options changed in the options window, one after the other: every
time the tool finishes, leaves as many objects as it says and no old ones, all numbers finite, and one undo takes its result away:
python dev/run_checks.py --events dev/events_options_redo.py"""
import importlib
import json
import math
import time

import bpy

ed = importlib.import_module(M + ".edges")
ce = importlib.import_module(M + ".curveedit")


def steps():
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    mm = 0.001 / bpy.context.scene.unit_settings.scale_length
    out = []

    def ok(name, good, got=""):
        out.append(bool(good))
        print("ok  " if good else "FAIL", name, got if not good else "")

    def ui(op, *a, **kw):
        with bpy.context.temp_override(window=win, area=area, region=region):
            return op(*a, **kw)

    def srf(n, f, nu=4, nv=4, w=None):
        k = lambda m: [0.0] * m + [1.0] * m             # noqa: E731
        P = [tuple(c * mm for c in f(i / (nu - 1), j / (nv - 1))) for i in range(nu) for j in range(nv)]
        o = root.create_cage(n, (nu - 1, nv - 1, k(nu), k(nv), nu, nv, P, w), [bpy.context.collection])
        root.rebuild_display(o)
        return o

    def crv(n, P, deg=3):
        o = ce.new_curve(bpy.context, n, sc.curve_from_cvs([tuple(c * mm for c in p) for p in P], deg, "uniform"))
        o.name = n
        return o

    def objects():
        return {o.name for o in bpy.data.objects if not o.get("sc_display")}

    def state(names):
        return [str(o.get("sc_surface", "")) + str(o.get("sc_curve", "")) + str([round(x / mm, 6) for x in o.get("sc_cv", ())]) + str(o.get("sc_trim", ""))
                for o in map(bpy.data.objects.get, sorted(names)) if o is not None]

    srf("A", lambda u, v: (100 * u, 100 * v, 12 * math.sin(3 * v) * u))
    srf("B", lambda u, v: (150 + 100 * u, 100 * v + 10 * u, 40 + 30 * u))
    srf("Floor", lambda u, v: (300 + 100 * u, 100 * v, 6 * u * v))
    srf("Wall", lambda u, v: (330 + 4 * v, 100 * v, -30 + 80 * u))
    srf("Dome", lambda u, v: (500 + 100 * u, 100 * v, 60 * u * (1 - u) + 30 * v * (1 - v)))
    s2 = math.sqrt(0.5)
    srf("Cyl", lambda u, v: ((700, 750, 750)[round(2 * u)], 100 * v, (0, 0, 50)[round(2 * u)]), 3, 2, [1.0, 1.0, s2, s2, 1.0, 1.0])
    crv("C1", [(0, 200, 0), (30, 200, 0), (60, 204, 0), (100, 200, 0)])
    crv("C2", [(100, 200, 0), (102, 230, 0), (98, 260, 0), (100, 300, 0)])
    crv("Space", [(200, 200, 0), (230, 230, 10), (260, 190, 25), (300, 200, 5)])
    crv("Ring", [(400, 200, 0), (500, 200, 20), (500, 300, 20), (400, 300, 0), (400, 200, 0)], 1)
    yield 0.4
    CASES = [
        ("curve_fillet", ["C1", "C2"], [], {}, 1, [("section", x) for x in ("CHAMFER", "CIRCULAR", "G2", "G3", "ARC", "TANGENT")] + [("size", "OFFSET"), ("size", "BOTH"), ("size", "CENTER"),
         ("explicit", True), ("degree", 3), ("degree", 4), ("degree", 6), ("section", "G2"), ("degree", 7), ("explicit", False), ("curvature_side", "SIDE1"), ("form", 0.5),
         ("construction", "CHORD"), ("specify", "TANGENT_OFFSET"), ("section", "ARC"), ("arc_range", 0.4), ("trim", True)]),
        ("blend_surface", [], [("A", "U1"), ("B", "U0")], {}, 1, [("continuity_a", "G2"), ("continuity_b", "G2"), ("continuity_a", "G3"), ("continuity_b", "G3"), ("tangent_a", 1.5), ("continuity_b", "G0")]),
        ("draft", ["C1"], [], {}, 1, [("angle", 10.0), ("flip_surface", True), ("flip_angle", True), ("length_mode", "PROJECTED")]),
        ("draft", [], [("Dome", "U1")], {}, 1, [("draft_type", "NORMAL"), ("angle", 10.0), ("flip_surface", True), ("length_mode", "PROJECTED"), ("draft_type", "DRAFT"), ("flip_surface", False)]),
        ("object_offset", ["Dome"], [], {}, 1, [("explicit", False), ("distance", 20 * mm), ("explicit", True), ("max_factor", 3.0)]),
        ("object_offset", ["Space"], [], {}, 1, [("explicit", False), ("distance", 8 * mm)]),
        ("curve_planarize", ["Space"], [], {}, 1, [("lock_ends", False), ("plane", "AXIS"), ("principal", "YZ"), ("plane", "VIEW"), ("plane", "USER"), ("lock_ends", True), ("plane", "BEST")]),
        ("surface_rebuild", ["Cyl"], [], {"rebuild_type": "NONRATIONAL"}, None, [("continuity_angle", 0.01), ("tolerance", 0.0001 * mm)]),
        ("smooth_hull", ["Dome"], [], {}, 0, [("factor", 0.5), ("iterations", 3), ("smooth_u", False)]),
        ("set_planar", ["Ring"], [], {}, 1, []),
        ("accelerated_surface", [], [("Dome", "U1")], {}, 1, [("continuity", "G3"), ("form", 0.3), ("normal_distance", 1 * mm), ("form", 2.0)]),
        ("surface_fillet", ["Floor", "Wall"], [], {}, 1, [("explicit_control", True), ("v_degree", 3), ("v_degree", 4), ("v_degree", 6), ("section", "G2_CURVATURE"), ("v_degree", 7), ("section", "G3_CURVATURE"),
         ("section", "G0_CHAMFER"), ("v_degree", 1), ("uniform", True), ("spans", 7)]),
    ]
    enter = lambda v: win.event_simulate(type='RET', value=v, x=region.x + region.width // 2, y=region.y + region.height // 2)        # noqa: E731
    for op, names, edges, first, count, changes in CASES:
        label = f"{op} {'+'.join(names) or edges[0][0]}"
        idname = "SURFCORE_OT_" + op
        if not hasattr(bpy.types, idname):
            ok(f"{label}: exists", False)
            continue
        props = getattr(bpy.ops.surfcore, op).get_rna_type().properties
        for o in bpy.context.view_layer.objects:
            o.select_set(False)
        ed.set_picked(bpy.context.scene, [])
        bpy.context.view_layer.objects.active = None
        root.remember_selection(bpy.context.view_layer)
        yield 0.2
        ui(bpy.ops.ed.undo_push, message="before " + label)
        had, before = objects(), state(objects())
        ui(getattr(bpy.ops.surfcore, op), 'INVOKE_DEFAULT', **first)        # (waits for picks: only then Blender keeps it as the last operation)
        yield 0.3
        for i, n in enumerate(names):
            bpy.data.objects[n].select_set(True)
            bpy.context.view_layer.objects.active = bpy.data.objects[n]
            root.remember_selection(bpy.context.view_layer)
            if op == "surface_fillet" and not i:                            # (its two sides come one after the other)
                yield 0.3
                for v in ('PRESS', 'RELEASE'):
                    enter(v)
                    yield 0.2
        if edges:
            ed.set_picked(bpy.context.scene, edges)
        yield 0.3
        ops = bpy.context.window_manager.operators
        if not len(ops) or ops[-1].bl_idname != idname:
            for v in ('PRESS', 'RELEASE'):
                enter(v)
                yield 0.2
            yield 0.6
        ops = bpy.context.window_manager.operators
        last = ops[-1] if len(ops) else None
        if last is None or last.bl_idname != idname:
            ok(f"{label}: runs", False, last and last.bl_idname)
            for v in ('PRESS', 'RELEASE'):
                win.event_simulate(type='ESC', value=v, x=region.x + region.width // 2, y=region.y + region.height // 2)
                yield 0.2
            continue
        ok(f"{label}: runs", count is None or len(objects() - had) >= count, sorted(objects() - had))
        n0 = len(objects() - had)
        for prop, value in changes:
            if prop not in props:
                ok(f"{label}: has {prop}", False)
                continue
            last = bpy.context.window_manager.operators[-1]
            was = state(objects())
            if isinstance(value, str) and value not in [e.identifier for e in props[prop].enum_items]:
                ok(f"{label}: {prop} has {value}", False, [e.identifier for e in props[prop].enum_items])
                continue
            setattr(last, prop, value)
            t = time.perf_counter()
            r = ui(bpy.ops.ed.undo_redo, 'EXEC_DEFAULT', True)
            t = time.perf_counter() - t
            yield 0.3
            new = objects() - had
            now = state(objects())
            good = all(math.isfinite(x) for o in map(bpy.data.objects.get, new) for x in o.get("sc_cv", ()))
            last = bpy.context.window_manager.operators[-1]
            ok(f"{label}: {prop} = {value}", r == {'FINISHED'} and last.bl_idname == idname and good and len(new) == n0 and t < 3.0, (r, last.bl_idname, good, sorted(new), n0, round(t, 2)))
            print("      ", "changes" if now != was else "SAME", f"{t:.2f} s", [json.loads(o["sc_surface"])["nu"] for o in map(bpy.data.objects.get, sorted(new)) if "sc_surface" in o],
                  [str(o.get("sc_report", ""))[:110] for o in map(bpy.data.objects.get, sorted(new)) if o.get("sc_report")][:1])
        ui(bpy.ops.ed.undo)
        yield 0.4
        ok(f"{label}: one undo takes it back", objects() == had and state(objects()) == before, sorted(objects() ^ had))
    # Smooth on a hull picked in Edit Mode
    dome = bpy.data.objects["Dome"]
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    ed.set_picked(bpy.context.scene, [])
    dome.select_set(True)
    bpy.context.view_layer.objects.active = dome
    root.remember_selection(bpy.context.view_layer)
    root.set_controls(dome, True)
    busy = root._busy
    root._busy = True
    try:
        ui(bpy.ops.object.mode_set, mode='EDIT')
    finally:
        root._busy = busy
    import bmesh
    bm = bmesh.from_edit_mesh(dome.data)
    bm.verts.ensure_lookup_table()
    for v in bm.verts:
        v.select = v.index // 4 == 1
    bmesh.update_edit_mesh(dome.data)
    a = [tuple(v.co) for v in bm.verts]
    ui(bpy.ops.ed.undo_push, message="hull")
    r = ui(bpy.ops.surfcore.smooth_hull, 'INVOKE_DEFAULT', factor=0.5)
    yield 0.4
    b = [tuple(v.co) for v in bmesh.from_edit_mesh(dome.data).verts]
    moved = {i for i, (p, q) in enumerate(zip(a, b)) if max(abs(x - y) for x, y in zip(p, q)) > 1e-6 * mm}
    ok("Smooth on a picked hull: its inner CVs move, nothing else", r == {'FINISHED'} and moved and moved <= {5, 6}, (r, moved))
    ui(bpy.ops.object.mode_set, mode='OBJECT')
    yield 0.3
    print(f"{sum(out)} passed, {len(out) - sum(out)} failed")
