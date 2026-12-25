# SPDX-License-Identifier: GPL-3.0-or-later
"""Stitch And Seam timings and results (python dev/run_checks.py --script dev/stitch_speed.py; --mm for a millimetre scene).
Environment: SC_CASES (comma list of the case names below, default all), SC_PROFILE=1 (cProfile of each case, top functions),
SC_REF_OUT (folder: each case's compute() result and the objects in the scene written there as JSON), SC_REF_IN (folder: compared with those, largest difference in mm),
SC_MOVE=1 (then the curve moved, the rebuild from history timed)."""
import cProfile
import io
import os
import json
import pstats
import sys
import time

import bpy
import numpy as np
from mathutils import Matrix

ss = sys.modules[M + ".stitchseam"]
se = sys.modules[M + ".surfedit"]
ctx = bpy.context
k = 0.001 / ctx.scene.unit_settings.scale_length

CASES = {
    "french200": (200, False, {}),
    "french200_notrim": (200, False, {"trim_stitch": False}),
    "french200_trimseam": (200, False, {"trim_seam": True}),
    "baseball200_trimseam": (200, False, {"seam_type": "BASEBALL", "trim_stitch": False, "trim_seam": True}),
    "baseball200": (200, False, {"seam_type": "BASEBALL"}),
    "baseball200_notrim": (200, False, {"seam_type": "BASEBALL", "trim_stitch": False}),
    "french2000": (2000, False, {}),
    "french5000": (5000, False, {}),
    "french20000": (20000, False, {}),
    "bent2000": (2000, True, {}),
    "bent5000": (5000, True, {}),
    "bent200": (200, True, {}),
    "bent200_baseball": (200, True, {"seam_type": "BASEBALL", "trim_seam": True}),
}


def plate(size, bent):
    pts = [(size * i / 3 * k, size * j / 3 * k, (size * 0.15 * ((i - 1.5) ** 2 / 2.25 + 0.4 * (j == 1) - 0.3 * (j == 2)) * k if bent else 0.0))
           for i in range(4) for j in range(4)]
    S = (3, 3, [0, 0, 0, 0, 1, 1, 1, 1], [0, 0, 0, 0, 1, 1, 1, 1], 4, 4, pts, None)
    so = root.create_cage("SPEED_plate", S, [ctx.collection])
    root.rebuild_display(so)
    uv = [(0.5, t) for t in np.linspace(0, 1, 21)]
    c = se._make_cos(ctx, "SPEED_line", root.sc.surface_eval(S, uv)[0], uv, so)
    return so, c


def plain(x):
    if isinstance(x, np.ndarray):
        return plain(x.tolist())
    if isinstance(x, dict):
        return {plain(a): plain(b) for a, b in x.items()}
    if isinstance(x, (list, tuple)):
        return [plain(v) for v in x]
    if isinstance(x, (np.floating, np.integer)):
        return x.item()
    return x


def diff(a, b, path="r"):
    """Largest difference of two plain results (numbers), or a string where the structure differs."""
    if isinstance(a, dict):
        if not isinstance(b, dict) or set(a) != set(b):
            return f"{path}: keys {sorted(map(str, a))} vs {sorted(map(str, b)) if isinstance(b, dict) else type(b)}"
        out = 0.0
        for key in a:
            d = diff(a[key], b[key], f"{path}[{key!r}]")
            if isinstance(d, str):
                return d
            out = max(out, d)
        return out
    if isinstance(a, list):
        if not isinstance(b, list) or len(a) != len(b):
            return f"{path}: length {len(a)} vs {len(b) if isinstance(b, list) else type(b)}"
        out = 0.0
        for i, (x, y) in enumerate(zip(a, b)):
            d = diff(x, y, f"{path}[{i}]")
            if isinstance(d, str):
                return d
            out = max(out, d)
        return out
    if isinstance(a, float) or isinstance(b, float):
        if a is None or b is None:
            return f"{path}: {a} vs {b}"
        return abs(float(a) - float(b))
    return 0.0 if a == b else f"{path}: {a!r} vs {b!r}"


got = {}
_compute = ss.compute


def compute(*a, **kw):
    t = time.perf_counter()
    r = _compute(*a, **kw)
    got["r"] = r
    got["s"] = got.get("s", []) + [time.perf_counter() - t]
    return r


def tell(prof):
    s = io.StringIO()
    pstats.Stats(prof, stream=s).sort_stats("cumulative").print_stats(int(os.environ.get("SC_TOP", 28)))
    pstats.Stats(prof, stream=s).sort_stats("tottime").print_stats(15)
    print("\n".join(line for line in s.getvalue().splitlines() if line.strip()), flush=True)


def built(before):
    """What stands in the scene after the run: every new object's keys and mesh."""
    out = {}
    for o in bpy.data.objects:
        if o.name in before:
            continue
        d = {q: (list(o[q]) if q == "sc_cv" else o[q]) for q in ("sc_surface", "sc_cv", "sc_trim", "sc_piece", "sc_shell") if q in o}
        d["parent"] = o.parent.name if o.parent else ""
        d["in"] = sorted(c.name for c in o.users_collection)
        d["at"] = [x for row in o.matrix_world for x in row]
        if o.type == 'MESH':
            for key, src, attr, n, kind in (("co", o.data.vertices, "co", 3, np.float32), ("vi", o.data.loops, "vertex_index", 1, np.int32),
                                            ("no", o.data.corner_normals, "vector", 3, np.float32)):
                a = np.zeros(len(src) * n, dtype=kind)
                src.foreach_get(attr, a)
                d[key] = a.tolist()
        out[o.name] = d
    return out


ss.compute = compute
names = [n for n in os.environ.get("SC_CASES", ",".join(CASES)).split(",") if n]
try:
    for name in names:
        size, bent, opts = CASES[name]
        before = {o.name for o in bpy.data.objects}
        colls = {c.name for c in bpy.data.collections}
        try:
            so, c = plate(size, bent)
            for o in ctx.selected_objects:
                o.select_set(False)
            c.select_set(True)
            ctx.view_layer.objects.active = c
            root.remember_selection(ctx.view_layer)
            prof = cProfile.Profile() if os.environ.get("SC_PROFILE") else None
            t0 = time.perf_counter()
            if prof:
                prof.enable()
            r = bpy.ops.surfcore.stitch_seam('EXEC_DEFAULT', **opts)
            t1 = time.perf_counter()
            ctx.view_layer.update()
            t2 = time.perf_counter()
            if prof:
                prof.disable()
            dt = t1 - t0
            res = json.loads(json.dumps(plain(got.get("r")))) if os.environ.get("SC_REF_IN") or os.environ.get("SC_REF_OUT") else None      # (keys as texts, as read back)
            n = {s: len(v) for s, v in (got.get("r") or {}).get("stitches", {}).items()}
            print(f"CASE {name}: {r} {dt:.2f} s, then the update {t2 - t1:.2f} s; compute() {[round(x, 2) for x in got.pop('s', [])]} s, "
                  f"stitches {n}", flush=True)
            if os.environ.get("SC_REF_OUT") or os.environ.get("SC_REF_IN"):          # (a 20 m seam: over a gigabyte)
                res = {"compute": res, "scene": plain(built(before))}
            if os.environ.get("SC_MOVE"):                # its history: the curve 5 mm over
                c.matrix_world = Matrix.Translation((5 * k, 0, 0)) @ c.matrix_world
                prof = cProfile.Profile() if prof else None
                t0 = time.perf_counter()
                if prof:
                    prof.runcall(ctx.view_layer.update)
                    tell(prof)
                else:
                    ctx.view_layer.update()
                print(f"MOVED {name}: {time.perf_counter() - t0:.2f} s; compute() {[round(x, 2) for x in got.pop('s', [])]} s", flush=True)
            if prof:
                tell(prof)
            tag = "m" if abs(k - 0.001) < 1e-9 else "mm"
            if os.environ.get("SC_REF_OUT"):
                with open(os.path.join(os.environ["SC_REF_OUT"], f"{name}_{tag}.json"), "w", encoding="utf-8") as f:
                    json.dump(res, f)
            if os.environ.get("SC_REF_IN"):
                p = os.path.join(os.environ["SC_REF_IN"], f"{name}_{tag}.json")
                if os.path.exists(p):
                    with open(p, encoding="utf-8") as f:
                        ref = json.load(f)
                    d = diff(ref, res)
                    print(f"COMPARE {name}: " + (d if isinstance(d, str) else f"largest difference {d:.3g} (scene units or uv; {d / k:.3g} mm)"), flush=True)
        finally:
            for o in [o for o in bpy.data.objects if o.name not in before]:
                bpy.data.objects.remove(o)
            for cl in [cl for cl in bpy.data.collections if cl.name not in colls]:
                bpy.data.collections.remove(cl)
finally:
    ss.compute = _compute
