# SPDX-License-Identifier: GPL-3.0-or-later
"""How long the steps of a working day take in a large model: made-up scenes of about 1500, 5000 or 20 000 surfaces (30 % trimmed, 7.5 % built with
history, curves for a tenth of them, 20 layers, groups), and the time of each step until its result is drawn.

    python dev/run_checks.py --events dev/bench_large.py            in a window with simulated input: every step (the yardstick)
    python dev/run_checks.py --script dev/bench_large.py            in the background: the steps that need no window (no drawing in the times)

Environment: BENCH_N=1500 (surfaces), BENCH_PART=pick,move,cv,show,shade,scaled,tools,files,bare (one or several; all: the default; bare: the same with
the add-on switched off, what Blender itself takes), BENCH_RUNS=5,
BENCH_SCENES=folder (the scene is kept there as a .blend file and opened again by the next part), BENCH_OUT=file.json (results are added to
what is in it), BENCH_LOG=file (progress),
BENCH_STATES=file (a checksum of all objects after every step and once more when it has been taken back: two versions of the add-on must give the same file), BENCH_PROFILE=1 (each step once more under cProfile: how much of it is Surfcore's own code; BENCH_TOP=8: its slowest functions). The scene of 20 000 takes some minutes to make; keep it with BENCH_SCENES.

A time is the median of the faster half of the runs (why: `usual`) in milliseconds: from the call (or the simulated event) until Blender comes back with the picture drawn
("shown"), and until it has nothing left to do ("idle": what timers do afterwards). "Surfcore" is the share of the time in the add-on's own Python code
and the native core, measured with cProfile, which slows Python down: a little more than it really is. The rest is Blender: its dependency graph, undo
steps, drawing."""
import cProfile
import hashlib
import json
import math
import os
import pstats
import re
import statistics
import sys
import time

import bmesh
import bpy
import numpy as np

N = int(os.environ.get("BENCH_N", "1500"))
PARTS = [p for p in os.environ.get("BENCH_PART", "").split(",") if p]
RUNS = int(os.environ.get("BENCH_RUNS", "5"))
SCENES, OUT = os.environ.get("BENCH_SCENES", ""), os.environ.get("BENCH_OUT", "")
TICKS = os.environ.get("BENCH_TICKS", "")
STATES = os.environ.get("BENCH_STATES", "")
PROFILE, TOP = os.environ.get("BENCH_PROFILE", "") == "1", int(os.environ.get("BENCH_TOP", "0"))
WINDOW = not bpy.app.background
EVENTS = WINDOW and bpy.app.use_event_simulate
k = 0.001 / bpy.context.scene.unit_settings.scale_length
mod = lambda n: sys.modules[M + "." + n]                                        # noqa: E731
PITCH = 110.0
GAP = 0.0005             # (with 0 the next call can come before Blender has drawn)
rows = {}


def full_speed():
    """Windows runs programs without the focus slower (EcoQoS: Python took 1.5 times as long): not this one, the user's Blender has the focus."""
    if sys.platform != "win32":
        return
    import ctypes

    class State(ctypes.Structure):
        _fields_ = [("Version", ctypes.c_ulong), ("ControlMask", ctypes.c_ulong), ("StateMask", ctypes.c_ulong)]
    k32, s = ctypes.windll.kernel32, State(1, 1 | 4, 0)                         # execution speed, timer resolution: not throttled
    k32.GetCurrentProcess.restype = ctypes.c_void_p
    k32.SetProcessInformation.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong]
    k32.SetProcessInformation(k32.GetCurrentProcess(), 4, ctypes.byref(s), ctypes.sizeof(s))                   # 4: ProcessPowerThrottling


def say(*a):
    """Printed, and at once in the file BENCH_LOG (run_checks.py shows the output at the end only)."""
    print(*a, flush=True)
    if os.environ.get("BENCH_LOG"):
        with open(os.environ["BENCH_LOG"], "a", encoding="utf-8") as fh:
            print(*a, file=fh)


# --------------------------------------------------------------------------- the scene

def tile(i):
    """The corner of tile i in mm: a square field, three floors 300 mm apart."""
    side = max(1, math.ceil(math.sqrt(N / 3)))
    return (i % side) * PITCH, (i // side % side) * PITCH, (i // side ** 2) * 300.0


def height(x, y):
    return 14 * math.sin(x / 170) * math.cos(y / 130) + 3 * math.sin(x / 31 + y / 47)


def patch(i, nu, nv, up=0.0, sx=100.0, sy=100.0):
    x, y, z = tile(i)
    P = [((x + sx * a / (nu - 1)) * k, (y + sy * b / (nv - 1)) * k, (z + up + height(x + sx * a / (nu - 1), y + sy * b / (nv - 1))) * k)
         for a in range(nu) for b in range(nv)]
    knots = lambda n: [0.0] * 4 + [j / (n - 3) for j in range(1, n - 3)] + [1.0] * 4          # noqa: E731
    return 3, 3, knots(nu), knots(nv), nu, nv, P, None


def hole(i):
    n = 24 + i % 5 * 8
    r = 0.2 + 0.03 * (i % 6)
    return [[(0, 0), (1, 0), (1, 1), (0, 1)], [(0.5 + r * math.cos(2 * math.pi * j / n), 0.5 + 0.8 * r * math.sin(2 * math.pi * j / n)) for j in range(n)]]


def build():
    """Per 40 surfaces: 12 trimmed, 2 skins between two curves, 1 surface offset. Layers of N / 20, groups of 25 in every other layer."""
    st, ce, cs = mod("surftools"), mod("curveedit"), mod("cadshare")
    ctx = bpy.context
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    t = time.perf_counter()
    layers = [mod("layers").new_layer(ctx.scene, f"BL{n:02d}") for n in range(20)]
    lcs = {lc.collection.name: lc for lc in ctx.view_layer.layer_collection.children}
    # the offset's history as its tool writes it
    ctx.view_layer.active_layer_collection = ctx.view_layer.layer_collection
    a = root.create_cage("BENCH_first", patch(0, 4, 4), [ctx.scene.collection])
    root.rebuild_display(a)
    ctx.view_layer.update()
    select([a])
    have = set(bpy.data.objects)
    bpy.ops.surfcore.surface_offset(distance=8 * k)
    spec = next(o for o in set(bpy.data.objects) - have if "sc_build" in o)["sc_build"]
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    n, group = 0, None
    layer = lambda i: layers[min(19, i * 20 // N)]                              # noqa: E731
    with root.displays_made_here():
        for later in (False, True):                     # what is built from others last: the places of its inputs are known then
            for i in range(N):
                j, L = i % 40, layer(i)
                if (j in (3, 6, 23)) != later and (later or j == 6):
                    continue
                if ctx.view_layer.active_layer_collection.collection != L:
                    ctx.view_layer.active_layer_collection = lcs[L.name]
                if j in (3, 23):
                    pair = [f"C{i:05d}a", f"C{i:05d}b"]
                    if later:
                        st.make_or_update(None, {"tool": "SKIN", "curves": pair}, f"S{i:05d}", [L])
                        continue
                    x, y, z = tile(i)
                    for c, off in zip(pair, (0.0, 90.0)):
                        pts = [((x + 25 * m) * k, (y + off) * k, (z + height(x + 25 * m, y + off)) * k) for m in range(5)]
                        ce.new_curve(ctx, c, root.sc.curve_from_cvs(pts, 3, "uniform")).name = c
                    continue
                if j == 6:                              # an offset of the surface before it
                    st.make_or_update(None, json.loads(spec.replace('"BENCH_first"', json.dumps(f"S{i - 1:05d}"))), f"S{i:05d}", [L])
                    continue
                ob = root.create_cage(f"S{i:05d}", patch(i, 4 + i % 3, 4 + i // 3 % 3), [L])
                if i % 10 in (1, 4, 7):
                    ob["sc_trim"] = json.dumps({"loops": hole(i)})
                root.rebuild_display(ob)
                if min(19, i * 20 // N) % 2 == 0 and j != 5:
                    if n % 25 == 0:
                        group = cs.new_group(ctx, f"G{n // 25:04d}")
                    n += 1
                    cs._parent(ob, group)
            ctx.view_layer.update()
            say(f"      {'built ones' if later else 'surfaces and curves'} made, {time.perf_counter() - t:.0f} s")
    ctx.view_layer.update()
    root.remember_selection(ctx.view_layer)
    say(f"BENCH scene made: {N} surfaces, {len(bpy.data.objects)} objects, {time.perf_counter() - t:.0f} s")


def select(obs):
    vl = bpy.context.view_layer
    for o in vl.objects.selected[:]:
        o.select_set(False)
    for o in obs:
        o.select_set(True)
    vl.objects.active = obs[-1] if obs else None
    root.remember_selection(vl)


# --------------------------------------------------------------------------- measuring

def digest():
    """Everything a step can have changed as one number: every object's name, stored data, place, points, materials, whether it is picked and shown."""
    h, vl = hashlib.blake2b(digest_size=10), bpy.context.view_layer
    h.update(f"{bpy.context.mode} {vl.objects.active and vl.objects.active.name}".encode())
    seen = set(vl.objects.keys())
    for o in sorted(bpy.data.objects.values(), key=lambda o: o.name):
        keys = [(n, v.to_list() if hasattr(v, "to_list") else v.to_dict() if hasattr(v, "to_dict") else v) for n, v in sorted(o.items()) if n.startswith("sc_")]
        keys = re.sub(r'"run": "[0-9a-f]+"', "", repr(keys))                     # (a run's number is drawn by lot)
        look = (o.select_get(), o.hide_get(), o.visible_get()) if o.name in seen else None
        h.update(repr((o.name, keys, [tuple(r) for r in o.matrix_world], look, o.parent and o.parent.name,
                       [m.material and m.material.name for m in o.material_slots], sorted(c.name for c in o.users_collection) if N < 2000 else 0)).encode())
        if o.type == 'MESH':
            co = np.empty(3 * len(o.data.vertices), np.float32)
            o.data.vertices.foreach_get("co", co)
            h.update(co.tobytes())
            at = np.empty(len(o.data.loops), np.int32)
            o.data.loops.foreach_get("vertex_index", at)
            h.update(at.tobytes())
            if o.mode == 'EDIT':
                h.update(repr([(tuple(v.co), v.select, v.hide) for v in bmesh.from_edit_mesh(o.data).verts]).encode())
    return h.hexdigest()


def note_state(name):
    with open(STATES, "a", encoding="utf-8") as fh:
        print(name, digest(), file=fh)


def memory():
    """(GB of memory this Blender has, GB free on the machine), None where that is not known."""
    if sys.platform != "win32":
        return None
    import ctypes
    a, b = (ctypes.c_uint64 * 10)(), (ctypes.c_uint64 * 8)()
    a[0], b[0] = 80, 64
    k32 = ctypes.windll.kernel32
    k32.GetCurrentProcess.restype = ctypes.c_void_p
    k32.K32GetProcessMemoryInfo(ctypes.c_void_p(k32.GetCurrentProcess()), a, 80)
    k32.GlobalMemoryStatusEx(b)
    return round(a[2] / 1e9, 1), round(b[2] / 1e9, 1)


def _source(f, seen={}):                                                         # noqa: B006
    """Does this function call an operator or let Blender update the scene? (cProfile does not see such calls: their time stands on it.)"""
    if f not in seen:
        import linecache
        lines, i = [], f[1]
        first = linecache.getline(f[0], i)
        depth = len(first) - len(first.lstrip())
        while (t := linecache.getline(f[0], i)) and (i == f[1] or not t.strip() or len(t) - len(t.lstrip()) > depth or t.lstrip().startswith((")", "def ", "@"))
                                                     and len(lines) < 3):
            lines.append(t)
            i += 1
        seen[f] = any(w in "".join(lines) for w in ("bpy.ops.", "layer.update()", "vl.update()", "_api_op("))
    return seen[f]


def split(pr, wall):
    """(Surfcore's seconds, all seconds, [(seconds, function)], Blender's seconds called for by Surfcore) of a profile of `wall` seconds (cProfile
    itself sees only Python). Blender's own part is everything outside the add-on's functions; small calls into Blender (a property, foreach_get) belong to the function that makes them."""
    st = pstats.Stats(pr).stats
    own, called, top = 0.0, 0.0, {}
    ours = lambda f: "surfcore_surfacing" in f[0].replace("\\", "/")            # noqa: E731
    lib = lambda f: any(w in f[0].replace("\\", "/") for w in ("numpy", "/json/", "/re/", "/re.py", "contextlib"))         # noqa: E731
    for f, (_cc, _nc, tt, _ct, callers) in st.items():
        if ours(f):
            if tt > 0.002 and _source(f):
                called += tt
                top[f] = top.get(f, 0.0) + tt
            else:
                own += tt
                top[f] = top.get(f, 0.0) + tt
        elif lib(f):
            own += tt
        else:
            for c, (_a, _b, t, _d) in callers.items():
                if ours(c):
                    own += t
                    top[c] = top.get(c, 0.0) + t
                elif lib(c):
                    own += t
    return own, wall, sorted(((t, f"{os.path.basename(f[0])}:{f[1]} {f[2]}" + (" (calls Blender)" if _source(f) else "")) for f, t in top.items()), reverse=True), called


def settle(limit=30.0):
    """Until Blender has nothing to do."""
    if not WINDOW:
        bpy.context.view_layer.update()
        return
    calm, end = 0, time.perf_counter() + limit
    while calm < 3 and time.perf_counter() < end:
        t = time.perf_counter()
        yield GAP
        calm = calm + 1 if time.perf_counter() - t < 0.03 else 0


def timed(name, do, before=None, after=None, runs=None, check=None):
    """`do` measured `runs` times; `before` (may be a generator) / `after` put things in place (not measured); check(): is the step's result there?
    Shown: until the first drawing with it."""
    shown, idle, good, prof, n = [], [], True, None, runs or RUNS
    for r in range(n + PROFILE):
        if before:
            it = before()
            if hasattr(it, "send"):
                yield from it
        yield from settle()
        pr = cProfile.Profile() if PROFILE and r == n else None
        t = time.perf_counter()
        if pr:
            pr.enable()
        do()
        if WINDOW:
            yield GAP
        else:
            bpy.context.view_layer.update()
        a = busy = time.perf_counter() - t
        ticks, calm, there = [a], 0, check is None or check()
        if pr and there:
            pr.disable()                                # (only up to here: what comes after is the picture drawn again, with more samples)
        while WINDOW and calm < 2 and time.perf_counter() - t < 120:
            t1 = time.perf_counter()
            yield GAP
            ticks.append(time.perf_counter() - t1)
            if ticks[-1] < 0.03:
                calm += 1
            else:
                calm, busy = 0, time.perf_counter() - t
            if not there and check():
                there, a = True, time.perf_counter() - t
                if pr:
                    pr.disable()
        if pr:
            pr.disable()
            prof = split(pr, a)
        if TICKS:
            say("      ticks:", " ".join(f"{1000 * x:.0f}" for x in ticks))
        if not pr:
            shown.append(a)
            idle.append(busy)
        if not there:
            good = False
            say("      not as it should be, run", r, "picked:", [o.name for o in bpy.context.view_layer.objects.selected if o is not None][:6])
        if STATES and r == 0:                           # (before `after` takes it back)
            note_state(name)
        if after:
            after()
        if a > 20 and not pr:                           # (once is enough)
            break
    row(name, shown, idle, good, prof)


def usual(T):
    """The median of the faster half. Every third drawing of a test window takes 0.3 to 0.5 s more, whatever is in it: measured 2026-12-28 with one surface
    in the file and the add-on switched off (a redraw: 3 ms, or 290 to 357 ms); a plain median of a few runs was now with it and now without."""
    return statistics.median(sorted(T)[:(len(T) + 1) // 2])


def row(name, shown, idle, good=True, prof=None):
    if STATES:
        note_state(name + " (at the end)")
    d = {"ms": round(1000 * usual(shown), 1), "idle_ms": round(1000 * usual(idle), 1), "median": round(1000 * statistics.median(shown), 1), "min": round(1000 * min(shown), 1),
         "max": round(1000 * max(shown), 1), "runs": len(shown), "ok": bool(good)}
    if prof:
        d["surfcore_share"] = round(prof[0] / max(prof[1], 1e-9), 3)
        d["surfcore_ms"] = round(1000 * prof[0], 1)
        d["called_ms"] = round(1000 * prof[3], 1)
        d["top"] = [[round(1000 * t, 1), f] for t, f in prof[2][:max(TOP, 5)]]
    rows[name] = d
    say(f"BENCH {N:6d}  {name:58s} {d['ms']:9.1f} ms  idle {d['idle_ms']:9.1f}  ({d['min']:.0f} - {d['max']:.0f}, {d['runs']})"
          + (f"  Surfcore {d['surfcore_ms']:.0f} of {1000 * prof[1]:.0f} ms = {100 * d['surfcore_share']:.0f} % (+ {d['called_ms']:.0f} ms Blender on its call)" if prof else "") + ("" if good else "  WRONG RESULT"))
    for t, f in (prof[2][:TOP] if prof else ()):
        say(f"             {1000 * t:9.1f} ms  {f}")


# --------------------------------------------------------------------------- the steps

def steps():
    full_speed()
    path = os.path.join(SCENES, f"bench_{N}_{'mm' if k == 1.0 else 'm'}.blend") if SCENES else ""
    if path and os.path.exists(path):
        t = time.perf_counter()
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
        yield 1.0
        say(f"BENCH scene opened: {len(bpy.data.objects)} objects, {time.perf_counter() - t - 1:.1f} s; memory (this Blender, free): {memory()} GB")
    else:
        build()
        if path:
            os.makedirs(SCENES, exist_ok=True)
            bpy.ops.wm.save_as_mainfile(filepath=path)
    win = bpy.context.window_manager.windows[0]
    ov = {"window": win}
    region = rv = area = None
    if WINDOW:
        from mathutils import Quaternion
        area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
        region = next(r for r in area.regions if r.type == 'WINDOW')
        rv = area.spaces.active.region_3d
        ov.update(area=area, region=region)
        area.spaces.active.shading.type = 'SOLID'
        area.spaces.active.clip_end = 1e6 * k
        area.spaces.active.overlay.show_relationship_lines = False
        side = math.ceil(math.sqrt(N / 3)) * PITCH
        rv.view_perspective, rv.view_rotation = 'PERSP', Quaternion((0.92, 0.36, 0.05, 0.14)).normalized()
    bpy.context.preferences.edit.undo_steps = 32
    bpy.context.preferences.edit.undo_memory_limit = 0
    ob = lambda n: bpy.data.objects[n]                                          # noqa: E731

    def op(f, *a, **kw):
        """An operator as from the UI (its undo step is made, it is the last operation)."""
        with bpy.context.temp_override(**ov):
            return f(*a, True, **kw) if a else f('EXEC_DEFAULT', True, **kw)

    def undo():
        op(bpy.ops.ed.undo)

    def mark(text="bench"):
        with bpy.context.temp_override(**ov):
            bpy.ops.ed.undo_push(message=text)

    def look(i, width):
        """The view over tile i, about `width` mm wide."""
        if rv is not None:
            x, y, z = tile(i)
            rv.view_location, rv.view_distance = ((x + 50) * k, (y + 50) * k, z * k), width * 1.1 * k

    def picked():
        return sorted(o.name for o in bpy.context.view_layer.objects.selected if o is not None and "sc_surface" in o)

    def pix(p):
        q = mod("viewmath").location_3d_to_region_2d(region, area.spaces.active.region_3d, p)
        return int(round(q[0])), int(round(q[1]))

    def middle(name):
        """A pixel where a click picks this surface (not one with a border of another surface behind it)."""
        o = ob(name)
        S = root.surface_tuple(o, world=True)
        for uv in ((u, v) for u in (0.12, 0.85, 0.2, 0.75, 0.08) for v in (0.5, 0.15, 0.85, 0.3, 0.7)):
            m = pix(tuple(root.sc.surface_eval(S, [uv])[0][0]))
            with bpy.context.temp_override(**ov):
                if mod("picking").pick_object_at(bpy.context, m, "COMPONENT") == o:
                    return m
        raise ValueError(name + " cannot be picked in this view")

    def send(kind, value, m, **mods):
        win.event_simulate(type=kind, value=value, x=region.x + m[0], y=region.y + m[1], **mods)

    def tool(name):
        with bpy.context.temp_override(**ov):
            bpy.ops.wm.tool_set_by_id(name=name)

    def click(m, **mods):
        send('LEFTMOUSE', 'PRESS', m, **mods)
        send('LEFTMOUSE', 'RELEASE', m, **mods)

    def drag(name, m, d, state, steps_=8, button='LEFTMOUSE'):
        """A drag from m by d pixels: the time of one mouse step (its median), then that of letting go. state(): something that must change."""
        yield from settle()
        send('MOUSEMOVE', 'NOTHING', m)
        yield 0.1
        s0 = state()
        send(button, 'PRESS', m)
        yield 0.1
        send('MOUSEMOVE', 'NOTHING', (m[0] + d[0] // 4, m[1] + d[1] // 4))          # (the drag begins)
        yield 0.2
        T, pr = [], cProfile.Profile() if PROFILE else None
        for j in range(1, steps_ + 1):
            if pr and j == steps_:
                pr.enable()
            t = time.perf_counter()
            send('MOUSEMOVE', 'NOTHING', (m[0] + d[0] // 4 + d[0] * j // steps_, m[1] + d[1] // 4 + d[1] * j // steps_))
            yield GAP
            T.append(time.perf_counter() - t)
        if pr:
            pr.disable()
            T_, T = T, T[:-1] or T
        row(name + ": one mouse step", T, T, state() != s0, split(pr, T_[-1]) if pr else None)
        end = lambda: send(button, 'RELEASE', (m[0] + d[0] // 4 + d[0], m[1] + d[1] // 4 + d[1]))            # noqa: E731
        yield from once(name + ": letting go", end)

    def once(name, do):
        yield from settle()
        pr = cProfile.Profile() if PROFILE else None
        t = time.perf_counter()
        if pr:
            pr.enable()
        do()
        yield GAP
        a = time.perf_counter() - t
        if pr:
            pr.disable()
        row(name, [a], [a], True, split(pr, a) if pr else None)
        yield from settle()

    free = [i for i in range(N) if i % 40 in (8, 12, 28, 32)]                    # plain surfaces, nothing built from them
    mid = min(free, key=lambda i: abs(i - N * 5 // 6 - math.ceil(math.sqrt(N / 3)) // 2))                    # (in the middle of the upper floor)
    one = f"S{mid:05d}"
    fed = f"S{mid // 40 * 40 + 5:05d}"                                          # an offset is built from it
    off = f"S{mid // 40 * 40 + 6:05d}"
    skin = f"S{mid // 40 * 40 + 3:05d}"
    cur = "C" + skin[1:] + "a"
    cvs = lambda n: tuple(np.array(root.cage_array(ob(n))).ravel())             # noqa: E731
    want = lambda p: not PARTS or p in PARTS                                    # noqa: E731
    look(mid, 900)
    select([])
    bpy.context.scene.surfcore_pick_mode = "OBJECT"
    if WINDOW:
        tool("surfcore.pick_tool")
    yield 1.0 if WINDOW else GAP
    yield from settle()
    mark("start")
    yield from settle(60)                                                       # (the borders of all surfaces are read)

    if want("pick"):
        if EVENTS:
            bpy.context.scene.surfcore_pick_mode = "COMPONENT"
            m = middle(one)
            send('MOUSEMOVE', 'NOTHING', m)
            yield 0.2
            yield from timed("pick one surface (Pick Component, click)", lambda: click(m), before=lambda: select([]), check=lambda: picked() == [one])
            other = middle(f"S{mid + 1:05d}")
            yield from timed("add another (Ctrl+click)", lambda: click(other, ctrl=True), before=lambda: select([ob(one)]), check=lambda: len(picked()) == 2)
            bpy.context.scene.surfcore_pick_mode = "OBJECT"
            grouped = next(i for i in range(mid - 200, N) if i > 2 * N // 3 and i % 10 == 2 and ob(f"S{i:05d}").parent is not None) if ob(one).parent is None else mid
            look(grouped, 900)
            yield 0.3
            g = middle(f"S{grouped:05d}")
            send('MOUSEMOVE', 'NOTHING', g)
            yield 0.2
            yield from timed("pick a group (Pick Object, click)", lambda: click(g), before=lambda: select([]), check=lambda: len(picked()) >= 2)
            look(mid, 900)
            yield 0.3

            def box(m0, m1):
                send('MOUSEMOVE', 'NOTHING', m0)
                yield 0.05
                send('LEFTMOUSE', 'PRESS', m0)
                yield 0.05
                for j in range(1, 5):
                    send('MOUSEMOVE', 'NOTHING', (m0[0] + (m1[0] - m0[0]) * j // 4, m0[1] + (m1[1] - m0[1]) * j // 4))
                    yield 0.05
            for name, view, m0, m1 in (("box pick, part of the view", 900, (region.width // 3, region.height // 3), (region.width * 2 // 3, region.height * 2 // 3)),
                                       ("box pick, the whole model", side * 2.4, (130, 60), (region.width - 400, region.height - 90))):
                if view != 900:
                    rv.view_location, rv.view_distance = (side / 2 * k, side / 2 * k, 300 * k), view * k
                bpy.context.scene.surfcore_pick_mode = "COMPONENT"
                least = 8 if view == 900 else N * 0.9

                def drawn():
                    select([])
                    yield from settle()
                    yield from box(m0, m1)                                      # noqa: B023
                yield from timed(name, lambda: send('LEFTMOUSE', 'RELEASE', m1), before=drawn, check=lambda: len(picked()) >= least)            # noqa: B023
                say("      picked:", len(picked()))
            look(mid, 900)
            bpy.context.scene.surfcore_pick_mode = "OBJECT"
        yield from timed("pick everything (All Objects)", lambda: op(bpy.ops.surfcore.pick_all), before=lambda: select([]), check=lambda: len(picked()) == N, runs=3)
        yield from timed("pick nothing, after everything", lambda: op(bpy.ops.surfcore.pick_nothing), before=lambda: select([o for o in bpy.data.objects if not o.get("sc_group")]),
                         check=lambda: not picked(), runs=3)

    if want("move"):
        select([])
        for what, name in (("a surface", one), ("a surface with an offset built from it", fed), ("a curve with a skin built from it", cur)):
            look(int(name[1:6]), 900)
            select([ob(name)])
            mark("before")
            yield from settle()
            place = lambda: tuple(ob(name).matrix_world.translation)            # noqa: E731, B023
            p0 = place()
            if EVENTS:
                tool("surfcore.move_tool")
                yield 0.4                                   # (its keys count from the next event loop on)
                yield from drag(f"move {what}", (region.width // 2, region.height // 2), (80, 40), place)
                # (slanting: with the pivot, here the origin, behind the viewer only the height of the mouse moves something)
                yield from settle()
            else:
                yield from timed(f"move {what}", lambda: op(bpy.ops.transform.translate, value=(3 * k, 0, 0)), after=undo, check=lambda: place() != p0)
                op(bpy.ops.transform.translate, value=(3 * k, 0, 0))
            p1 = place()
            yield from timed(f"undo the move of {what}", undo, after=lambda: op(bpy.ops.ed.redo), check=lambda: np.allclose(place(), p0) and p1 != p0)
            undo()
            yield from settle()
            yield from timed(f"redo the move of {what}", lambda: op(bpy.ops.ed.redo), after=undo, check=lambda: np.allclose(place(), p1))
            if EVENTS:
                tool("surfcore.pick_tool")

    if want("cv"):
        look(int(fed[1:]), 500)
        pick_ = lambda: select([ob(fed)])                                       # noqa: E731
        ctl = lambda show, scope="ACTIVE": op(bpy.ops.surfcore.controls, show=show, scope=scope)              # noqa: E731
        yield from timed("Controls on, one surface", lambda: ctl(True), before=pick_, after=lambda: ctl(False), check=lambda: root.controls_on(ob(fed)))
        yield from timed("Controls off, one surface", lambda: ctl(False), before=lambda: (pick_(), ctl(True)), check=lambda: not root.controls_on(ob(fed)))
        pick_()
        ctl(True)
        yield from settle()
        mode = lambda m: op(bpy.ops.surfcore.pick_mode, mode=m)                 # noqa: E731
        yield from timed("Pick CV (into Edit Mode)", lambda: mode("CV"), after=lambda: mode("OBJECT"), check=lambda: bpy.context.mode == 'EDIT_MESH')
        yield from timed("back to Pick Object", lambda: mode("OBJECT"), before=lambda: mode("CV"), check=lambda: bpy.context.mode == 'OBJECT')
        import bmesh
        mode("CV")
        yield from settle()
        with bpy.context.temp_override(**ov):
            o = ob(fed)
            bm = bmesh.from_edit_mesh(o.data)
            bm.verts.ensure_lookup_table()
            bm.verts[5].select_set(True)
            bm.select_flush_mode()
            bmesh.update_edit_mesh(o.data)
        mark("CV picked")
        yield from settle()
        c0, b0 = cvs(fed), cvs(off)
        if EVENTS:
            tool("surfcore.move_tool")
            yield 0.4                                   # (its keys count from the next event loop on)
            yield from drag("drag a CV, an offset is built from the surface", pix(ob(fed).matrix_world @ ob(fed).data.vertices[5].co), (40, 12), lambda: cvs(fed))
        else:
            yield from timed("move a CV, an offset is built from the surface", lambda: op(bpy.ops.transform.translate, value=(0, 0, 2 * k)), after=undo, check=lambda: cvs(fed) != c0)
            op(bpy.ops.transform.translate, value=(0, 0, 2 * k))
        yield from settle()
        c1, b1 = cvs(fed), cvs(off)
        yield from timed("undo the CV's move", undo, after=lambda: op(bpy.ops.ed.redo), check=lambda: cvs(fed) == c0 != c1)
        say("      the offset followed:", b1 != b0)
        undo()
        yield from settle()
        yield from timed("redo the CV's move", lambda: op(bpy.ops.ed.redo), after=undo, check=lambda: cvs(fed) == c1)
        mode("OBJECT")
        ctl(False)
        yield from settle()
        yield from timed("Controls on, all", lambda: ctl(True, "ALL"), after=undo, runs=2, check=lambda: root.controls_on(ob(one)))
        ctl(True, "ALL")
        yield from settle()
        yield from timed("Controls off, all", lambda: ctl(False, "ALL"), after=undo, runs=2, check=lambda: not root.controls_on(ob(one)))
        ctl(False, "ALL")
        yield from settle()

    if want("show"):
        vis = lambda action: op(bpy.ops.surfcore.visibility, action=action)     # noqa: E731
        hidden = lambda n: ob(n).hide_get()                                     # noqa: E731
        some = [f"S{i:05d}" for i in range(min(N, 500))]
        yield from timed("hide one surface", lambda: vis("HIDE"), before=lambda: select([ob(one)]), after=undo, check=lambda: hidden(one))
        yield from timed("hide 500 surfaces", lambda: vis("HIDE"), before=lambda: select([ob(n) for n in some]), after=undo, check=lambda: all(map(hidden, some)), runs=3)
        yield from timed("Hide Unselected, all but one", lambda: vis("HIDE_UNSELECTED"), before=lambda: select([ob(one)]), after=undo, check=lambda: hidden(fed) and not hidden(one), runs=3)
        select([ob(one)])
        vis("HIDE_UNSELECTED")
        yield from settle()
        yield from timed("show all, all but one hidden", lambda: vis("SHOW_ALL"), after=undo, check=lambda: not hidden(fed), runs=3)
        vis("SHOW_ALL")
        yield from settle()
        c = bpy.data.collections["BL02"]
        mod("layers").select_layers(bpy.context.scene, [c])
        lay = lambda show: op(bpy.ops.surfcore.layer_visibility, show=show)     # noqa: E731
        seen = next(o.name for o in c.objects if "sc_surface" in o)
        yield from timed("layer off", lambda: lay(False), before=lambda: lay(True), check=lambda: not ob(seen).visible_get())
        yield from timed("layer on", lambda: lay(True), before=lambda: lay(False), check=lambda: ob(seen).visible_get())
        lay(True)

    if want("shade"):
        select([])
        scene = bpy.context.scene

        def shade(name, on):
            with bpy.context.temp_override(**ov):
                setattr(bpy.context.scene, name, on)
        mat = lambda: root.display_child(ob(one)).material_slots[0].material.name           # noqa: E731
        plain = mat()
        for label, prop in (("Zebra", "surfcore_zebra"), ("Curvature Evaluation", "surfcore_curv_eval"), ("Isophotes", "surfcore_iso_eval")):
            if not hasattr(scene, prop):
                say("      no such shade:", prop)
                continue
            shade(prop, True)                                                   # (the first time its nodes are made and shaders compiled)
            yield from settle(60)
            shade(prop, False)
            yield from settle(60)
            yield from timed(f"{label} on", lambda: shade(prop, True), after=lambda: shade(prop, False), check=lambda: mat() != plain, runs=3)          # noqa: B023
            shade(prop, True)
            yield from settle(60)
            yield from timed(f"{label} off", lambda: shade(prop, False), after=lambda: shade(prop, True), check=lambda: mat() == plain, runs=3)         # noqa: B023
            shade(prop, False)
            yield from settle(60)

    if want("scaled") and EVENTS:
        np_, nm = mod("nonprop"), mod("nonpropmath")
        from mathutils import Quaternion as Q
        rot, persp = rv.view_rotation.copy(), rv.view_perspective
        for label, width in (("a part in view", 900.0), ("the whole model in view", side * 1.3)):
            rv.view_perspective, rv.view_rotation = 'ORTHO', Q((0.7071068, 0.7071068, 0.0, 0.0))
            look(int(fed[1:]), width)
            select([ob(fed)])
            op(bpy.ops.surfcore.controls, show=True, scope="ACTIVE")
            select([ob(fed)])
            op(bpy.ops.surfcore.pick_mode, mode="CV")
            yield from settle()
            pane = lambda: np_._panes.get(region.as_pointer())                  # noqa: E731

            def on():
                np_.set_box(win, area, region, (region.width // 4, region.height // 2 - 40), (region.width * 3 // 4, region.height // 2 + 40))

            def off_():
                if pane() is not None:
                    op(bpy.ops.surfcore.toggle_nonproportional, 'INVOKE_DEFAULT')
            yield from timed(f"scaled view on, {label}", on, after=off_, check=lambda: pane() is not None, runs=3)
            on()
            yield from settle()
            o = ob(fed)
            p = np.array(root.to_world(o, root.cage_points(o)))[5]
            mp = pane().map
            pane().show(nm.Map(mp.axes, p, mp.sx, mp.sy, mp.at))
            area.tag_redraw()
            yield from settle()
            yield from timed(f"scaled view, a redraw, {label}", area.tag_redraw)
            at = tuple(int(round(c)) for c in pane().map.pixels(p)[0])
            send('MOUSEMOVE', 'NOTHING', at)
            yield 0.1
            click(at)
            yield from settle()
            tool("surfcore.move_tool")
            yield 0.4                                   # (its keys count from the next event loop on)
            yield from drag(f"scaled view, drag a CV, {label}", at, (30, 20), lambda: cvs(fed))
            yield from settle()
            undo()
            yield from settle()
            off_()
            tool("surfcore.pick_tool")
            op(bpy.ops.surfcore.pick_mode, mode="OBJECT")
            select([ob(fed)])
            op(bpy.ops.surfcore.controls, show=False, scope="ACTIVE")
            yield from settle()
        rv.view_rotation, rv.view_perspective = rot, persp
        look(mid, 900)
        yield 0.2

    if want("tools"):
        ce, ctx = mod("curveedit"), bpy.context
        x, y, z = tile(mid)
        z += 120
        ctx.view_layer.active_layer_collection = ctx.view_layer.layer_collection
        P = {"ta": [(x + 25 * i, y, z + 3 * i) for i in range(5)], "tb": [(x + 25 * i, y + 100, z + 2 * i * i) for i in range(5)],
             "tc": [(x, y + 25 * i, z) for i in range(5)], "td": [(x + 100, y + 25 * i, z + 12 + 5 * i) for i in range(5)]}
        for n, p in P.items():
            q = ce.new_curve(ctx, n, root.sc.curve_from_cvs([tuple(c * k for c in r) for r in p], 3, "uniform"))
            q.name = n
        flat = lambda n, p: root.create_cage(n, (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2, [tuple(c * k for c in r) for r in p], None),            # noqa: E731
                                             [ctx.scene.collection])
        for o in (flat("floor", [(x + a, y + b, z + 100) for a in (0, 100) for b in (0, 100)]),
                  flat("wall", [(x + 40, y + b, z + 100 + c) for b in (0, 100) for c in (-40, 60)])):
            root.rebuild_display(o)
        ctx.view_layer.update()
        mark("inputs")
        yield from settle()
        have = {o.name for o in bpy.data.objects}
        new = lambda: [o.name for o in bpy.data.objects if o.name not in have and "sc_surface" in o]            # noqa: E731
        last = lambda: bpy.context.window_manager.operators[-1]                 # noqa: E731
        for label, inputs, run, prop, values in (
                ("Skin", ["ta", "tb"], lambda: op(bpy.ops.surfcore.skin), "explicit_control", (True, False)),
                ("Square", ["ta", "td", "tb", "tc"], lambda: op(bpy.ops.surfcore.square), None, ()),
                ("Surface Fillet", ["floor", "wall"], lambda: op(bpy.ops.surfcore.surface_fillet, section="G1_CIRCULAR", radius=10 * k), "radius", (12 * k, 9 * k))):
            pick_ = lambda: (select([]), [select([ob(n) for n in inputs[:j + 1]]) for j in range(len(inputs))])                         # noqa: E731, B023
            pick_()
            mark("picked")
            yield from timed(f"{label}: build", run, after=undo, check=lambda: len(new()) == 1)
            run()
            yield from settle()
            if WINDOW and prop:
                state = lambda: json.dumps(sorted((n, list(ob(n)["sc_cv"])) for n in new()))                    # noqa: E731
                n_, s = [0], [state()]

                def change():
                    setattr(last(), prop, values[n_[0] % 2])                    # noqa: B023
                    n_[0] += 1                                                  # noqa: B023
                    if mod("floatopts").enabled():
                        mod("floatopts")._update()                              # (what its timer does up to 0.2 s later: the tool runs again)
                    else:
                        op(bpy.ops.ed.undo_redo)

                def other():
                    s.append(state())                                           # noqa: B023
                    if len(new()) != 1 or s[-1] == s[-2]:                       # noqa: B023
                        say("      ", new(), last().bl_idname, getattr(last(), prop, None), s[-1][:90])          # noqa: B023
                    return len(new()) == 1 and s[-1] != s[-2]                   # noqa: B023
                yield from timed(f"{label}: a changed option", change, check=other)
            undo()
            yield from settle()
            yield from timed(f"{label}: undo it", undo, before=lambda: (pick_(), mark("picked"), run()), check=lambda: not new(), runs=3)       # noqa: B023
        for n in (*P, "floor", "wall"):
            for o in reversed(root.with_display(ob(n))):
                bpy.data.objects.remove(o)
        yield from settle()

    if want("files"):
        import tempfile
        folder = tempfile.mkdtemp(prefix="bench_")
        select([])
        count = lambda: sum("sc_surface" in o for o in bpy.data.objects)        # noqa: E731
        runs = 1 if N > 10000 else 3
        for label, ext, exp, imp in (("IGES", "igs", bpy.ops.surfcore.export_iges, bpy.ops.surfcore.import_iges),
                                     ("STEP", "stp", bpy.ops.surfcore.export_step, bpy.ops.surfcore.import_step)):
            f = os.path.join(folder, "bench." + ext)
            yield from timed(f"{label} export, all", lambda: op(exp, filepath=f, scope="ALL"), check=lambda: os.path.getsize(f) > 1000 * N, runs=runs)          # noqa: B023
            say(f"      {os.path.getsize(f) / 1e6:.1f} MB")
        f = os.path.join(folder, "bench.blend")
        yield from timed("save the file", lambda: op(bpy.ops.wm.save_as_mainfile, filepath=f, copy=True), check=lambda: os.path.getsize(f) > 0, runs=runs)
        say(f"      {os.path.getsize(f) / 1e6:.1f} MB")

        def open_():
            bpy.ops.wm.open_mainfile(filepath=f, load_ui=False)
        yield from timed("open the file", open_, check=lambda: count() == N, runs=runs)
        for label, ext, imp in (("IGES", "igs", bpy.ops.surfcore.import_iges), ("STEP", "stp", bpy.ops.surfcore.import_step)):
            f2 = os.path.join(folder, "bench." + ext)

            def empty():
                bpy.ops.wm.read_homefile(use_empty=False, load_ui=False)
                bpy.context.scene.unit_settings.scale_length = 0.001 / k
                bpy.data.batch_remove(list(bpy.data.objects))
            yield from timed(f"{label} import into an empty file", lambda: op(imp, filepath=f2), before=empty, check=lambda: count() == N, runs=runs)            # noqa: B023
        import shutil
        shutil.rmtree(folder, ignore_errors=True)

    if want("bare"):                                    # Blender alone in the same scene: what no add-on can go below
        import addon_utils
        look(mid, 900)
        select([ob(one)])
        yield from settle()
        disp = root.display_child(ob(one)).name
        place = lambda: tuple(ob(one).matrix_world.translation)                 # noqa: E731
        seen = next(o.name for o in bpy.data.collections["BL02"].objects if "sc_surface" in o)
        addon_utils.disable(M, default_set=False)
        with bpy.context.temp_override(**ov):
            bpy.ops.wm.tool_set_by_id(name="builtin.select_box")
        yield 1.0
        yield from timed("Blender alone: a redraw", area.tag_redraw if WINDOW else lambda: None)
        yield from timed("Blender alone: pick one object", lambda: ob(one).select_set(True), before=lambda: ob(one).select_set(False), check=lambda: ob(one).select_get())
        p = [place()]

        def shift():
            p[0] = place()
            ob(one).location.x += 3 * k
        yield from timed("Blender alone: move one object, a step", shift, check=lambda: place() != p[0])
        mark("before")
        step = lambda: op(bpy.ops.transform.translate, value=(3 * k, 0, 0))     # noqa: E731
        yield from timed("Blender alone: move one object, with its undo step", step, after=undo)
        step()
        yield from settle()
        yield from timed("Blender alone: undo it", undo, after=lambda: op(bpy.ops.ed.redo))
        yield from timed("Blender alone: redo it", lambda: op(bpy.ops.ed.redo), before=undo)
        yield from timed("Blender alone: hide one object", lambda: ob(disp).hide_set(True), after=lambda: ob(disp).hide_set(False))

        def eye(hide):
            next(c for c in bpy.context.view_layer.layer_collection.children if c.name == "BL02").hide_viewport = hide
        yield from timed("Blender alone: layer off", lambda: eye(True), after=lambda: eye(False), check=lambda: not ob(seen).visible_get())
        yield from timed("Blender alone: layer on", lambda: eye(False), before=lambda: eye(True), check=lambda: ob(seen).visible_get())
        made = []

        def make():
            made.append(bpy.data.objects.new("bare", bpy.data.meshes.new("bare")))
            bpy.context.scene.collection.objects.link(made[-1])
        yield from timed("Blender alone: make an object", make)
        mat = bpy.data.materials.new("bare")

        def paint(m):
            for o in bpy.context.scene.objects.values():
                if "sc_display" in o and len(o.material_slots):
                    o.material_slots[0].link = 'OBJECT' if m else 'DATA'
                    if m:
                        o.material_slots[0].material = m
        yield from timed("Blender alone: another material on every surface", lambda: paint(mat), after=lambda: paint(None), runs=3)

    if OUT:
        have = {}
        if os.path.exists(OUT):
            with open(OUT, encoding="utf-8") as fh:
                have = json.load(fh)
        have.setdefault(f"{N}{'' if WINDOW else ' background'}", {}).update(rows)
        with open(OUT, "w", encoding="utf-8") as fh:
            json.dump(have, fh, indent=1)
    bad = [n for n, d in rows.items() if not d["ok"]]
    say(f"BENCH memory (this Blender, free): {memory()} GB")
    say(f"BENCH ended: {len(rows)} steps, {len(bad)} with a wrong result {bad}")


if not EVENTS:
    for _ in steps():
        pass
