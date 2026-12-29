# SPDX-License-Identifier: GPL-3.0-or-later
"""Surfcore Surfacing beside Surfcore Exchange: a file with switches from Exchange is taken over with its versions, sets and shaders; both add-ons in one Blender.

    set SURFCORE_EXCHANGE_BLEND=file.blend, python dev/test_exchange.py          (writes the file)
    python dev/run_checks.py --events dev/switch_exchange.py                     (the same variable)"""
import os
import sys

import addon_utils
import bpy


def steps():
    def ok(what, good, *info):
        print("ok  " if good else "FAIL", what, *([] if good else info), flush=True)
    sw = sys.modules[M + ".switches"]
    path = os.environ["SURFCORE_EXCHANGE_BLEND"]

    def geo():
        return [o for o in bpy.data.objects if ("sc_iges" in o or root.is_surface(o)) and not o.get("sc_display")]

    def state(s):
        return [(c.name, c[sw.CHILD], sum(o in below for o in geo())) for c in sw.children_of(s) for below in [set(c.children_recursive)]]

    def seen():
        bpy.context.view_layer.update()
        return sorted(o.name for o in geo() if all(x.visible_get() and not x.hide_render for x in root.with_display(o)) and not o.name.startswith("wheel"))
    with bpy.data.libraries.load(path) as (src, _dst):
        n = len(src.objects)
    bpy.ops.wm.open_mainfile(filepath=path)
    s = bpy.data.objects["Car"]
    was, rec = state(s), sw.record(s)
    for _i in range(200):
        yield 0.2
        if not any("sc_iges" in o for o in bpy.data.objects):
            break
    yield 0.6
    s = bpy.data.objects["Car"]
    ok("an Exchange file with switches: all objects are Surfcore's now, the versions are the same", not any("sc_iges" in o for o in bpy.data.objects) and state(s) == was
       and sw.record(s) == rec and len(was) == 3, n, was, state(s))
    want = {c.name: sorted(o.name for o in geo() if o in set(c.children_recursive)) for c in sw.children_of(s)}
    got = {}
    for c in list(sw.children_of(s)):
        bpy.ops.surfcore.variant_show(switch="Car", state=c[sw.CHILD])
        got[c.name] = seen()
    ok("   each version shows its own surfaces, in renders too", got == want, {k: (len(got[k]), len(want[k])) for k in got})
    v = bpy.context.scene.surfcore_variants
    got = []
    for i in range(len(v.sets)):
        bpy.ops.surfcore.variant_play(index=i)
        got.append(next((k for k, names in want.items() if names == seen()), None))
    ok("   its Variant Sets still play", len(got) == 2 and None not in got and len(set(got)) == 2, got)
    w = bpy.data.objects.get("Wheel")
    kids = sw.children_of(w) if w is not None else []
    ok("   single surfaces as versions: their states and what is shown stay", [k.name for k in kids] == ["wheel 0", "wheel 1"] and all(root.is_surface(k) and sw.CHILD in k for k in kids)
       and sw.record(w)["show"] == kids[1][sw.CHILD] and [k.visible_get() for k in kids] == [False, True], [(k.name, dict(k).keys()) for k in kids])
    # ---- both add-ons in one Blender
    sys.path.insert(0, os.path.join(TREE, "dev"))
    import release
    import shutil
    ext = os.path.join(os.environ["BLENDER_USER_EXTENSIONS"], "user_default", "surfcore_exchange")
    for name, f in release.exchange_files().items():
        os.makedirs(os.path.dirname(os.path.join(ext, name)), exist_ok=True)
        shutil.copyfile(f, os.path.join(ext, name))
    X = "bl_ext.user_default.surfcore_exchange"
    bpy.ops.extensions.repo_refresh_all()

    def panels():
        return hasattr(bpy.types, "SURFCOREX_PT_variants"), hasattr(bpy.types, "SURFCORE_PT_panel"), hasattr(bpy.types.Scene, "surfcore_variants"), hasattr(bpy.types, "SURFCORE_OT_shader_drag")
    addon_utils.enable(X)
    ok("Exchange switched on beside Surfcore Surfacing: only the latter's panels and commands", panels() == (False, True, True, True), panels())
    addon_utils.disable(X)
    ok("   and off again: nothing of Surfcore Surfacing is lost", panels() == (False, True, True, True) and bpy.ops.surfcore.variant_show(switch="Car", state="!All") == {'FINISHED'}, panels())
    addon_utils.disable(M)
    addon_utils.enable(X)
    ok("Exchange alone: its own panels", panels() == (True, False, True, True), panels())
    addon_utils.enable(M)
    ok("Surfcore Surfacing switched on after it: its panels take their place", panels() == (False, True, True, True), panels())
    addon_utils.disable(X)
    ok("   Exchange off: nothing lost, no error", panels() == (False, True, True, True) and bpy.ops.surfcore.variant_show(switch="Car", state="!None") == {'FINISHED'}, panels())
    yield 0.5
