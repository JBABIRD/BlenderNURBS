# SPDX-License-Identifier: GPL-3.0-or-later
"""How long Align's Auto Detect takes from the click to the shown result in bench_large.py's models (BENCH_N, BENCH_SCENES, BENCH_RUNS as there), in ms: the
search, the alignment, all of the tool's own work after the press, the pick itself apart. At the end a surface as long as the whole model beside
all the others: more in reach than can be looked at.

    BENCH_N=20000 BENCH_SCENES=folder python dev/run_checks.py --events dev/bench_align_auto.py"""
import os

_path = os.path.join(TREE, "dev", "bench_large.py")
exec(compile(open(_path, encoding="utf-8").read(), _path, "exec"))              # (its scene and helpers)
_steps = steps


def steps():
    full_speed()
    path = os.path.join(SCENES, f"bench_{N}_{'mm' if k == 1.0 else 'm'}.blend") if SCENES else ""
    if path and os.path.exists(path):
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
        yield 1.0
    else:
        build()
        if path:
            bpy.ops.wm.save_as_mainfile(filepath=path)
    from mathutils import Quaternion, Vector
    aa, pr, vm = mod("autoalign"), mod("prompts"), mod("viewmath")
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    rv = region.data
    area.spaces.active.clip_end = 1e6 * k
    took = {}

    def timing(owner, name):
        f = getattr(owner, name)

        def g(*a, **kw):
            t = time.perf_counter()
            try:
                return f(*a, **kw)
            finally:
                took[name] = took.get(name, 0.0) + time.perf_counter() - t
        setattr(owner, name, g)
    timing(pr, "ctrl_click_adds")
    timing(aa, "clicked")
    over = lambda: bpy.context.temp_override(window=win, area=area, region=region)                # noqa: E731
    bpy.context.scene.surfcore_pick_mode = "OBJECT"

    def one(p, width):
        rv.view_perspective, rv.view_rotation = 'ORTHO', Quaternion((1, 0, 0, 0))
        rv.view_location, rv.view_distance = Vector(p), width * k
        for o in bpy.context.selected_objects:
            o.select_set(False)
        root.remember_selection(bpy.context.view_layer)
        yield 0.5
        with over():
            bpy.ops.surfcore.align('INVOKE_DEFAULT', True)
        yield 0.3
        x, y = (int(round(q)) for q in vm.location_3d_to_region_2d(region, rv, Vector(p)))
        took.clear()
        aa._now.pop("seconds", None)
        win.event_simulate(type='MOUSEMOVE', value='NOTHING', x=region.x + x, y=region.y + y)
        yield 0.1
        took.clear()
        win.event_simulate(type='LEFTMOUSE', value='PRESS', x=region.x + x, y=region.y + y)
        yield 0.05
        win.event_simulate(type='LEFTMOUSE', value='RELEASE', x=region.x + x, y=region.y + y)
        yield 1.0
        st, s = aa._now["st"], aa._now.get("seconds")
        got = None if st is None or s is None else (st.me["name"], st.me["edge"], len(st.cands), st.cands[st.i]["name"] if st.i is not None else None)
        t = dict(took)
        t0 = time.perf_counter()
        if st is not None:
            win.event_simulate(type='TAB', value='PRESS', x=region.x + x, y=region.y + y)
            yield 0.6
        win.event_simulate(type='ESC', value='PRESS', x=region.x + x, y=region.y + y)
        yield 0.05
        win.event_simulate(type='ESC', value='RELEASE', x=region.x + x, y=region.y + y)
        yield 0.5
        one.got = got, s, t, t0
    side = max(1, math.ceil(math.sqrt(N / 3)))
    top = 2 * side * side                               # (the uppermost floor is the one the click meets)
    out = []
    todo = [i for i in range(min(N - 1, top + side // 2 * side + 5), N - 1) if i % 40 not in (3, 4, 5, 6, 23) and i % side < side - 1][:3 * RUNS]
    for i in todo:
        x, y, z = tile(i)
        yield from one(((x + 92) * k, (y + 50) * k, (z + height(x + 92, y + 50)) * k), 400)
        got, s, t, _ = one.got
        if got is None:
            print("  nothing taken at tile", i)
            continue
        out.append((s["search"], s["align"], s["before"], t.get("clicked", 0), t.get("ctrl_click_adds", 0), s["looked"], s["cut"], got))
    for r in out:
        print("  search %.1f  align %.1f  kept %.1f  all %.1f  (the pick before it %.1f)  looked at %d%s  %s" % (
            *(1e3 * v for v in r[:5]), r[5], "  CUT" if r[6] else "", r[7]))
    med = lambda j: 1e3 * sorted(r[j] for r in out)[len(out) // 2]                    # noqa: E731
    top_ = lambda j: 1e3 * max(r[j] for r in out)                                    # noqa: E731
    print(f"AUTO {N} surfaces, {len(out)} clicks, median / largest ms: search {med(0):.1f} / {top_(0):.1f}, align {med(1):.1f} / {top_(1):.1f}, "
          f"all {med(3):.1f} / {top_(3):.1f}, the pick {med(4):.1f} / {top_(4):.1f}")
    # a strip along the whole model, above it
    W = side * PITCH
    kn = [0.0] * 4 + [1.0] * 4
    zt = 700.0
    P = [((-200 + 60 * a) * k, (W * b / 3) * k, zt * k) for a in range(4) for b in range(4)]
    s = root.create_cage("STRIP", (3, 3, kn, kn, 4, 4, P, None), [bpy.context.scene.collection])
    root.rebuild_display(s)
    bpy.context.view_layer.update()
    yield 1.0
    for _ in range(2):
        yield from one((-40 * k, 0.5 * W * k, zt * k), 900)
        got, s, t, _t = one.got
        print("AUTO the long strip:", "nothing taken" if got is None else "search %.0f, align %.0f, all %.0f ms, looked at %d%s %s" % (
            1e3 * s["search"], 1e3 * s.get("align", 0), 1e3 * t.get("clicked", 0), s["looked"], ", the limit ended it" if s["cut"] else "", got))
