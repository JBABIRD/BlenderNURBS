# SPDX-License-Identifier: GPL-3.0-or-later
"""The Variants panel with simulated mouse and keys: states and sets clicked, hotkeys (given, asked about, used), parenting in the Outliner, Alt+H,
undo, Shift+D, a pick in the view:

    python dev/run_checks.py --events dev/events_switches.py            (SWITCH_SHOTS=folder: pictures of the window on the way)"""
import math
import os

import bpy

SHOTS = os.environ.get("SWITCH_SHOTS", "")


def steps():
    import sys
    from mathutils import Quaternion, Vector
    sw, va, cs, vm, P, sl = (sys.modules[M + n] for n in (".switches", ".variants", ".cadshare", ".viewmath", ".picking", ".shaderlib"))
    wm = bpy.context.window_manager
    win = wm.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    side = next(r for r in area.regions if r.type == 'UI')
    go, k = bpy.ops.surfcore, 0.001 / bpy.context.scene.unit_settings.scale_length

    def ok(what, good, *info):
        print("ok  " if good else "FAIL", what, *([] if good else info), flush=True)

    def shot(name):
        if SHOTS:
            with bpy.context.temp_override(window=win, area=area, region=region):
                bpy.ops.screen.screenshot(filepath=os.path.join(SHOTS, name + ".png"))

    def send(kind, value, m, **mods):
        win.event_simulate(type=kind, value=value, x=int(round(m[0])), y=int(round(m[1])), **mods)

    def spot(x, y, z=0.0):
        p = vm.location_3d_to_region_2d(region, region.data, Vector((x * k, y * k, z * k)))
        return region.x + p[0], region.y + p[1]

    def click(m, **mods):
        send('MOUSEMOVE', 'NOTHING', m, **mods)
        yield 0.15
        send('LEFTMOUSE', 'PRESS', m, **mods)
        yield 0.05
        send('LEFTMOUSE', 'RELEASE', m, **mods)
        yield 0.5

    def key(kind, m, **mods):
        send('MOUSEMOVE', 'NOTHING', m)
        yield 0.1
        send(kind, 'PRESS', m, **mods)
        yield 0.05
        send(kind, 'RELEASE', m, **mods)
        yield 0.5

    def step(op):
        with bpy.context.temp_override(window=win, area=area, region=region):
            op()
        yield 0.5

    def D(name):
        return bpy.data.objects[name]

    def seen():
        bpy.context.view_layer.update()
        return sorted(o.name for o in bpy.context.scene.objects if root.is_surface(o)
                      and all(x.visible_get() and not x.hide_render for x in root.with_display(o)))

    def surface(name, f, group, nu=4, nv=4):
        """A cubic surface through f(s, t) in mm (as CVs)."""
        K = [0.0] * 4 + [1.0] * 4
        pts = [tuple(c * k for c in f(i / 3, j / 3)) for i in range(nu) for j in range(nv)]
        o = root.create_cage(name, (3, 3, K, K, nu, nv, pts, None), [bpy.context.scene.collection])
        root.rebuild_display(o)
        cs._parent(o, group)
        return o

    def wheel(name, x, group, r, n):
        """A plain ring of n spokes: a mesh."""
        vs, fs = [], []
        for i in range(48):
            a = math.tau * i / 48
            for q, y in ((r, -110), (r, -60), (0.72 * r, -100), (0.72 * r, -60)):
                vs.append(((x + q * math.cos(a)) * k, y * k, q * math.sin(a) * k))
        for i in range(48):
            a, b = 4 * i, 4 * ((i + 1) % 48)
            fs += [(a, b, b + 1, a + 1), (a, a + 2, b + 2, b), (a + 2, a + 3, b + 3, b + 2)]
        for i in range(n):
            a, w, base = math.tau * i / n, 0.07 * r * 10 / n, len(vs)
            for q, s in ((0.0, -1), (0.75 * r, -1), (0.75 * r, 1), (0.0, 1)):
                vs.append(((x + q * math.cos(a) - s * w * math.sin(a)) * k, -98 * k, (q * math.sin(a) + s * w * math.cos(a)) * k))
            fs.append((base, base + 1, base + 2, base + 3))
        me = bpy.data.meshes.new(name)
        me.from_pydata(vs, [], fs)
        me.shade_smooth()
        o = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(o)
        cs._parent(o, group)

    # ---- the example: two bumper-like versions and two wheels
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    ctx = bpy.context
    round_, sharp = cs.new_group(ctx, "Bumper V1"), cs.new_group(ctx, "Bumper V2")
    for g, tag, edge, depth in ((round_, "V1", 0.0, 90), (sharp, "V2", 45.0, 150)):
        surface(f"upper {tag}", lambda s, t: (-700 + 1400 * s, -depth * math.sin(math.pi * s) ** 0.5 - 60 * (1 - t) - edge * (1 - t), 260 + 160 * t), g)
        surface(f"lower {tag}", lambda s, t: (-700 + 1400 * s, -depth * math.sin(math.pi * s) ** 0.5 - 60 * t + edge * (1 - t) * (s * (1 - s) * 4), 40 + 220 * t), g)
    if True:
        surface("lip V2", lambda s, t: (-520 + 1040 * s, -190 - 90 * t - 60 * math.sin(math.pi * s), 40 - 25 * t), sharp)
    five, ten = cs.new_group(ctx, "5 spokes"), cs.new_group(ctx, "10 spokes")
    for g, n in ((five, 5), (ten, 10)):
        for x in (-900, 900):
            wheel(f"wheel {n} {'L' if x < 0 else 'R'}", x, g, 230, n)
    bpy.context.view_layer.update()
    rv = region.data
    rv.view_perspective, rv.view_rotation = 'ORTHO', Quaternion((0.80, 0.57, 0.09, 0.13)).normalized()
    rv.view_location, rv.view_distance = Vector((330 * k, 0, 180 * k)), 3300 * k
    sp = area.spaces.active
    sp.shading.type, sp.show_region_ui, sp.clip_end = 'SOLID', True, 1e5 * k
    sp.overlay.show_floor = sp.overlay.show_axis_x = sp.overlay.show_axis_y = False
    yield 0.6
    side.active_panel_category = "Surfacing"
    P.apply_pick(ctx, P.group_members(round_) + P.group_members(sharp), "REPLACE")
    yield from step(lambda: go.switch_create('EXEC_DEFAULT', True, switch_name="Bumper"))
    P.apply_pick(ctx, [*five.children, *ten.children], "REPLACE")
    yield from step(lambda: go.switch_create('EXEC_DEFAULT', True, switch_name="Wheels"))
    yield 0.5
    shot("1_switches")
    v = ctx.scene.surfcore_variants
    V1, V2, five_, ten_ = (sorted(o.name for o in g.children if root.is_surface(o)) for g in (round_, sharp, five, ten))

    def at(x, y):
        """A place in the panel, counted from the window's left and upper edge (1700 x 1100)."""
        return x, win.height - y

    def tyres():
        return [n for n in ("5", "10") if D(f"wheel {n} L").visible_get() and D(f"wheel {n} R").visible_get()]
    NEXT, B1, B2, W2, DEFAULTS, NEW_SET = at(1290, 304), at(1160, 333), at(1160, 362), at(1160, 461), at(1250, 502), at(1085, 543)
    ok("start", seen() == V1 and tyres() == ["5"], seen(), tyres())
    # ---- the two buttons at the very top of the sidebar
    SHADERS, VARIANTS = at(1083, 179), at(1267, 179)
    yield from click(VARIANTS)
    ok("button Variants: closed", not wm.surfcore_variants_panel and not wm.surfcore_shader_panel)
    shot("0_closed")
    yield from click(SHADERS)
    ok("button Shaders: open", wm.surfcore_shader_panel and not wm.surfcore_variants_panel)
    shot("0_shaders")
    yield from click(SHADERS)
    ok("button Shaders: closed", not wm.surfcore_shader_panel)
    yield from click(VARIANTS)
    ok("button Variants: open", wm.surfcore_variants_panel and seen() == V1, seen())
    # ---- clicks on states
    yield from click(B2)
    ok("a click on a state", seen() == V2 and tyres() == ["5"], seen())
    yield from click(B2)
    ok("again: it stays", seen() == V2, seen())
    yield from click(at(1261, 304))
    ok("previous", seen() == V1, seen())
    yield from click(NEXT)
    yield from click(NEXT)
    ok("next, from the last to the first", seen() == V1, seen())
    yield from click(W2)
    yield from click(B2)
    ok("wheels and bumper", seen() == V2 and tyres() == ["10"], seen(), tyres())
    yield from step(bpy.ops.ed.undo)
    ok("undo of a click", seen() == V1 and tyres() == ["10"], seen(), tyres())
    yield from step(bpy.ops.ed.redo)
    ok("redo", seen() == V2 and tyres() == ["10"], seen(), tyres())
    # ---- sets
    v = bpy.context.scene.surfcore_variants
    yield from click(NEW_SET)
    v = bpy.context.scene.surfcore_variants
    v.sets[0].name = "Sport"
    yield from click(DEFAULTS)
    ok("Defaults", seen() == V1 and tyres() == ["5"], seen(), tyres())
    yield from click(NEW_SET)
    v = bpy.context.scene.surfcore_variants
    v.sets[1].name = "Base"
    side.tag_redraw()
    yield 0.4
    shot("2_sets")
    S1, S2 = at(1150, 584), at(1150, 613)
    yield from click(S1)
    ok("a click on a set", seen() == V2 and tyres() == ["10"], seen(), tyres())
    yield from click(S2)
    ok("the other set", seen() == V1 and tyres() == ["5"], seen(), tyres())
    yield from step(bpy.ops.ed.undo)
    ok("undo of a set", seen() == V2 and tyres() == ["10"], seen(), tyres())
    # ---- the Outliner: the node Wheels dragged onto the node Bumper (Shift: Blender's way to set the parent)
    p, q = at(1545, 181), at(1550, 152)
    send('MOUSEMOVE', 'NOTHING', p)
    yield 0.2
    send('LEFTMOUSE', 'PRESS', p)
    yield 0.2
    for i in range(1, 9):
        send('MOUSEMOVE', 'NOTHING', (p[0], p[1] + (q[1] - p[1]) * i / 8), shift=True)
        yield 0.08
    yield 0.2
    send('LEFTMOUSE', 'RELEASE', q, shift=True)
    yield 0.6
    ok("dragged onto a switch in the Outliner: a hidden state", D("Wheels").parent == D("Bumper") and not tyres() and seen() == V2, D("Wheels").parent, tyres())
    yield from step(bpy.ops.ed.undo)
    ok("undo of the drag", D("Wheels").parent is None and tyres() == ["10"] and seen() == V2, D("Wheels").parent, tyres(), seen())
    # ---- picks in the view (before the keys: after a simulated key the next drag is lost)
    names = lambda: sorted(o.name for o in bpy.context.selected_objects if not o.get("sc_display"))
    yield from step(lambda: go.pick_mode('INVOKE_DEFAULT', mode="OBJECT"))
    yield from click(spot(-300, -160, 200))
    ok("Pick Object: the shown version, not the switch", set(V2) <= set(names()) and "Bumper" not in names() and not set(V1) & set(names()), names())
    yield from step(lambda: bpy.ops.object.select_all(action='SELECT'))
    ok("Select All: nothing hidden", not set(V1) & set(names()) and not {"wheel 5 L", "wheel 5 R"} & set(names()), names())
    yield from step(lambda: bpy.ops.object.select_all(action='DESELECT'))
    # ---- Alt+H by the key
    mid = spot(0, 0, 600)
    root.hide_object(D(V2[0]))
    yield 0.3
    yield from key('H', mid, alt=True)
    yield 0.5
    ok("Alt+H: what was hidden by hand comes back, the other version stays hidden", seen() == V2 and tyres() == ["10"], seen(), tyres())
    # ---- hotkeys
    yield from step(lambda: go.variant_hotkey('INVOKE_DEFAULT', kind="STATE", target="Bumper", state=D("Bumper V1")[sw.CHILD]))
    yield from key('ONE', mid, ctrl=True, alt=True)
    ok("a free key is taken at once", sw.record(D("Bumper"))["keys"] == {D("Bumper V1")[sw.CHILD]: "Ctrl+Alt+ONE"}, sw.record(D("Bumper"))["keys"], va.used_by(bpy.context, "Ctrl+Alt+ONE"))
    print("    keys in use:", {n: va.used_by(bpy.context, n) for n in ("ONE", "Ctrl+Z", "G", "Shift+D", "Ctrl+Alt+ONE", "Alt+H", "F5")})
    yield from key('ONE', mid, ctrl=True, alt=True)
    ok("the hotkey of a state", seen() == V1 and tyres() == ["10"], seen(), tyres())
    yield from step(lambda: go.variant_hotkey('INVOKE_DEFAULT', kind="SET", target="0"))
    yield from key('G', mid)
    yield 0.5
    shot("3_key_in_use")
    ok("a key in use: asked first", bpy.context.scene.surfcore_variants.sets[0].key == "", bpy.context.scene.surfcore_variants.sets[0].key)
    yield from key('ESC', mid)
    yield from step(lambda: go.variant_hotkey('INVOKE_DEFAULT', kind="SET", target="0"))
    yield from key('F7', mid, alt=True)
    yield from key('F7', mid, alt=True)
    ok("the hotkey of a set", seen() == V2 and tyres() == ["10"], seen(), tyres(), va._keys["on"])
    yield from key('Z', mid, ctrl=True)
    ok("Ctrl+Z", seen() == V1, seen())
    yield from step(lambda: go.variant_hotkey('INVOKE_DEFAULT', kind="STATE", target="Bumper", state=D("Bumper V1")[sw.CHILD]))
    yield from key('DEL', mid)
    ok("Delete: no hotkey", not sw.record(D("Bumper"))["keys"], sw.record(D("Bumper"))["keys"])
    yield from click(S1)
    yield from key('ONE', mid, ctrl=True, alt=True)
    ok("the removed key does nothing", seen() == V2, seen())
    # ---- Shift+D of a version, placed with Return
    P.apply_pick(bpy.context, P.group_members(D("Bumper V2")), "REPLACE")
    yield 0.3
    yield from key('D', spot(0, -200, 200), shift=True)
    send('MOUSEMOVE', 'NOTHING', spot(0, -200, 400))
    yield 0.2
    yield from key('RET', spot(0, -200, 500))              # (with a click its release would be one more step: a pick)
    kids = [c.name for c in sw.children_of(D("Bumper"))]
    ok("Shift+D: a new state, hidden", len(kids) == 3 and seen() == V2, kids, seen())
    print("   ", kids, D("Bumper")[sw.KEY])
    yield from step(bpy.ops.ed.undo)
    yield 0.4
    ok("undone", [c.name for c in sw.children_of(D("Bumper"))] == ["Bumper V1", "Bumper V2"] and seen() == V2, seen(), [c.name for c in D("Bumper").children], D("Bumper")[sw.KEY])
    # ---- New Version by its button, with a menu on the picture
    yield from step(lambda: bpy.ops.object.select_all(action='DESELECT'))
    P.apply_pick(bpy.context, [D(V2[0])], "REPLACE")
    yield 0.3
    yield from click(at(1255, 263))
    new = sorted(o.name for o in D("Bumper V3").children if root.is_surface(o)) if "Bumper V3" in bpy.data.objects else []
    ok("New Version", len(new) == len(V2) and seen() == new, seen(), new)
    yield from click(at(1319, 391))
    shot("4_menu")
    yield from key('ESC', at(1319, 391))
    for menu, node in (("switch", {"surfcore_switch_node": D("Bumper")}), ("global_keys", {"surfcore_switch_node": D("Bumper")}),
                       ("entry", {"surfcore_switch_node": D("Wheels")}), ("set", {"surfcore_variant_set": bpy.context.scene.surfcore_variants.sets[0]}),
                       ("group", {"surfcore_variant_group": None})):              # (each drawn once: an error would be printed)
        with bpy.context.temp_override(window=win, area=area, region=region, **{k_: x for k_, x in node.items() if x is not None}):
            bpy.ops.wm.call_menu(name="SURFCORE_MT_variant_" + menu)
        yield 0.3
        yield from key('ESC', mid)
    for menu in ("SURFCORE_MT_edit", "SURFCORE_MT_windows"):
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.wm.call_menu(name=menu)
        yield 0.3
        if menu == "SURFCORE_MT_edit":
            shot("6_edit_menu")
        yield from key('ESC', mid)
    # ---- the Outliner: V1 dragged out of the switch, and in again
    out = next(a for a in win.screen.areas if a.type == 'OUTLINER')
    win_ = next(r for r in out.regions if r.type == 'WINDOW')
    with bpy.context.temp_override(window=win, area=out, region=win_):
        D("Bumper V1").parent = None
        bpy.ops.wm.call_menu(name="OUTLINER_MT_object")     # (drawn outside of an Outliner Blender prints an error about its entry Unlink)
    yield 0.5
    shot("7_outliner_menu")
    yield from key('ESC', mid)
    ok("V1 taken out: visible", set(V1) <= set(seen()), seen())
    with bpy.context.temp_override(window=win, area=out, region=win_):
        for o in bpy.context.view_layer.objects:
            o.select_set(False)
        D("Bumper V1").select_set(True)
        D("Bumper").select_set(True)
        bpy.context.view_layer.objects.active = D("Bumper")
        bpy.ops.object.parent_set(type='OBJECT', keep_transform=True)
    yield 0.5
    ok("Set Parent: in again, hidden", not set(V1) & set(seen()) and "Bumper V1" in [c.name for c in sw.children_of(D("Bumper"))], seen())
    shot("5_end")
