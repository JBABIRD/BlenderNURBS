# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress run of renaming: every object of a file renamed, for a file of what each tool leaves (dev/query_edit_survey.py harvest FOLDER).
No old name may be left in the stored data; when the inputs are moved, everything built from them must end where it does without the
renaming (CVs, trims, meshes, places). Several Blenders side by side:

    HARVEST=FOLDER PART=0/4 python dev/run_checks.py --script dev/stress_rename.py          (PART=1/4 ... the other quarters)

STRESS_ONLY=word,... only files with these words in the name. Prints STRESS PASS / FAIL per file."""
import glob
import json
import os
import time
import zlib

import bpy
import numpy as np

KEYS = ("sc_cv", "sc_surface", "sc_curve", "sc_trim")
WORDS = ("piece", "part", "kind", "curve_name")                                 # "fillet", "offset": also words of the tools
SHOWN = ("sc_comment", "sc_report", "sc_metadata", "sc_shell")              # texts, not links
i, n = map(int, os.environ.get("PART", "0/1").split("/"))
only = [w for w in os.environ.get("STRESS_ONLY", "").split(",") if w]
files = [f for f in sorted(glob.glob(os.path.join(os.environ["HARVEST"], "*__*.blend"))) if not only or any(w in os.path.basename(f) for w in only)]
R = root.renames


def nums(v):
    """The numbers of a stored value, in order."""
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return []
    if hasattr(v, "to_dict"):
        v = v.to_dict()
    elif hasattr(v, "to_list"):
        v = v.to_list()
    if isinstance(v, dict):
        return [x for k in sorted(v) for x in nums(v[k])]
    if isinstance(v, (list, tuple)):
        return [x for q in v for x in nums(q)]
    return [float(v)] if isinstance(v, (int, float)) else []


def state(names):
    """{the name before: numbers} of every object."""
    out = {}
    for o in bpy.data.objects:
        if o.get("sc_display"):
            continue
        s = [x for k in KEYS if k in o for x in nums(o[k])] + [x for r in o.matrix_world for x in r]
        if o.type == 'MESH' and "sc_cv" not in o:
            c = np.empty(3 * len(o.data.vertices), dtype=np.float32)
            o.data.vertices.foreach_get("co", c)
            s += c.tolist()
        out[names.get(o.name, o.name)] = np.array(s)
    return out


def inputs():
    """Up to four objects that something is built from and that are not themselves built, in the order of their names."""
    used = root.names_in_use()
    obs = [o for o in bpy.data.objects if o.name in used and not o.get("sc_display") and "sc_build" not in o and "sc_align" not in o
           and "sc_blend" not in o and "sc_sblend" not in o and "sc_corner" not in o and o.parent is None and o.type in {'MESH', 'CURVE', 'SURFACE'}]
    return sorted(o.name for o in obs)[:4]


def move(names):
    """These objects go to the side, each a bit further."""
    for j, n in enumerate(names):
        o = bpy.data.objects[n]
        d = max(o.dimensions) or 0.01
        o.location.x += 0.013 * d * (j + 1)
        o.location.z += 0.007 * d
    bpy.context.view_layer.update()


def left(old):
    """The stored places that still name an object by its old name."""
    found = []

    def walk(v, p):
        if isinstance(v, str):
            if v[:1] in ("{", "["):
                try:
                    return walk(json.loads(v), p)
                except ValueError:
                    pass
            if v in old and p.rsplit(".", 1)[-1] not in WORDS or any(v.endswith("|" + a) or v.startswith(a + "|") for a in old):
                found.append(f"{p}={v[:40]}")
        elif isinstance(v, dict):
            for a, b in v.items():
                walk(a, p + ".key")
                walk(b, f"{p}.{a if a not in old else '*'}")
        elif isinstance(v, (list, tuple)):
            for x in v:
                walk(x, p + "[]")
    for o in [*bpy.data.objects, *bpy.data.scenes]:
        for k in o.keys():
            v = o[k]
            if k not in SHOWN and k.startswith(("sc_", "surfcore_")) and not (k == "sc_symm_of" and "sc_picture" not in o):
                walk(v.to_dict() if hasattr(v, "to_dict") else v.to_list() if hasattr(v, "to_list") else v, k)
    return sorted(set(found))


bad = done = 0
t0 = time.time()
for f in files[i::n]:
    case = os.path.basename(f)[:-6]
    try:
        bpy.ops.wm.open_mainfile(filepath=f, load_ui=False)
        bpy.context.view_layer.update()
        moved = inputs()
        move(moved)
        want = state({})
        bpy.ops.wm.open_mainfile(filepath=f, load_ui=False)
        bpy.context.view_layer.update()
        before = state({})
        back = {}
        for j, o in enumerate([o for o in bpy.data.objects if not o.get("sc_display")]):
            new = f'N\u00fc "{j}" {zlib.crc32(o.name.encode()) % 997}'
            back[new] = o.name
            o.name = new
            if j % 3 == 0:
                bpy.context.view_layer.update()
        bpy.context.view_layer.update()
        rest = left(set(back.values()))
        same = state(back)
        still = [k for k in before if k not in same or before[k].shape != same[k].shape or not np.allclose(before[k], same[k], atol=1e-9)]
        new = {b: a for a, b in back.items()}
        move([new[n] for n in moved])
        got = state(back)
        off = {}
        for k in want:
            if k not in got or got[k].shape != want[k].shape:
                off[k] = "gone" if k not in got else "other size"
            elif want[k].size and np.abs(got[k] - want[k]).max() > 1e-6:
                off[k] = float(np.abs(got[k] - want[k]).max())
        ok = not rest and not still and not off
        info = {"moved": moved, "left": rest[:6], "changed by the renaming": still[:4], "off": dict(list(off.items())[:5])}
    except Exception as e:
        ok, info = False, repr(e)
    done += 1
    bad += not ok
    if not ok:
        print("STRESS FAIL", case, info, flush=True)
print(f"STRESS {done - bad} passed, {bad} failed ({time.time() - t0:.0f} s)")
