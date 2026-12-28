# SPDX-License-Identifier: GPL-3.0-or-later
"""Shaders dragged into the view and clicked (simulated input), from the sidebar's swatches and from the asset shelf, and Apply Shaders:

    python dev/run_checks.py --events dev/events_shader_drop.py           (SHADER_SHOTS=folder: pictures of the window on the way)

After every step: which surface has which shader, what is picked, and that one Undo takes one step back."""
import os

import bpy

SHOTS = os.environ.get("SHADER_SHOTS", "")


def steps():
    import sys
    from mathutils import Quaternion, Vector
    vm, sl, sd, sa, bd = (sys.modules[M + n] for n in (".viewmath", ".shaderlib", ".shaderdrop", ".shaderassets", ".borders"))
    win = bpy.context.window_manager.windows[0]
    wm = bpy.context.window_manager
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    side = next(r for r in area.regions if r.type == 'UI')
    shelf = next(r for r in area.regions if r.type == 'ASSET_SHELF')
    k = 0.001 / bpy.context.scene.unit_settings.scale_length
    here = {"mouse": (0, 0)}

    def ok(what, good, *info):
        print("ok  " if good else "FAIL", what, *([] if good else info))

    def shot(name):
        if SHOTS:
            with bpy.context.temp_override(window=win, area=area, region=region):
                bpy.ops.screen.screenshot(filepath=os.path.join(SHOTS, name + ".png"))

    def send(kind, value, m, **mods):
        here["mouse"] = m
        win.event_simulate(type=kind, value=value, x=int(round(m[0])), y=int(round(m[1])), **mods)

    def spot(x, y=30.0, r=None):
        r = r or region
        p = vm.location_3d_to_region_2d(r, r.data, Vector((x * k, y * k, 0.0)))
        return r.x + p[0], r.y + p[1]

    def drag(a, b, end='RELEASE', look=None):
        """Press at a, move to b, let go (or end with the right button / Esc)."""
        send('MOUSEMOVE', 'NOTHING', a)
        yield 0.15
        send('LEFTMOUSE', 'PRESS', a)
        yield 0.15
        for i in range(1, 9):
            send('MOUSEMOVE', 'NOTHING', (a[0] + (b[0] - a[0]) * i / 8, a[1] + (b[1] - a[1]) * i / 8))
            yield 0.05
        yield 0.2
        if look is not None:
            look()
        if end == 'RELEASE':
            send('LEFTMOUSE', 'RELEASE', b)
        else:
            send(end, 'PRESS', b)
            yield 0.1
            send(end, 'RELEASE', b)
            yield 0.1
            send('LEFTMOUSE', 'RELEASE', b)
        yield 0.5

    def click(m, button='LEFTMOUSE'):
        send('MOUSEMOVE', 'NOTHING', m)
        yield 0.15
        send(button, 'PRESS', m)
        yield 0.1
        send(button, 'RELEASE', m)
        yield 0.5

    def step(op):
        with bpy.context.temp_override(window=win, area=area, region=region):
            op()
        yield 0.5

    def on():
        out = {}
        for o in bpy.context.scene.objects:
            if sl.takes(o):
                m = sl.shader_on(o)
                if m is not None:
                    out[o.name] = m.name
        return out

    def picks():
        return {o.name for o in bpy.context.selected_objects if sl.takes(o)}

    def look(what, want, sel):
        ok(what, on() == want and picks() == set(sel) and not sd._state["handles"], on(), picks(), len(sd._state["handles"]))

    def patch(name, x, y=0.0, hole=False):
        o = root.create_cage(name, (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2,
                                    [((x + 60 * a) * k, (y + 60 * b) * k, 0.0) for a in (0, 1) for b in (0, 1)], None), [bpy.context.scene.collection])
        if hole:
            import json
            o["sc_trim"] = json.dumps({"loops": [[[0, 0], [1, 0], [1, 1], [0, 1]], [[0.25, 0.25], [0.25, 0.75], [0.75, 0.75], [0.75, 0.25]]]})
        root.rebuild_display(o)
        return o

    def pick(*names):
        bpy.ops.object.select_all(action='DESELECT')
        for n in names:
            bpy.data.objects[n].select_set(True)
        if names:
            bpy.context.view_layer.objects.active = bpy.data.objects[names[0]]
        bpy.context.view_layer.update()
        root.remember_selection(bpy.context.view_layer)
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.ed.undo_push(message="pick")

    def find(key, r, xs, ys):
        """Where a swatch is: pressed and dragged a little until the step says it holds this shader."""
        for y in ys:
            for x in xs:
                m = (r.x + x, r.y + y)
                send('MOUSEMOVE', 'NOTHING', m)
                yield 0.05
                send('LEFTMOUSE', 'PRESS', m)
                yield 0.05
                for d in (4, 9, 14):
                    send('MOUSEMOVE', 'NOTHING', (m[0] + d, m[1]))
                    yield 0.03
                got = sd._state["key"] if sd._state["handles"] else ""
                if sd._state["handles"]:
                    send('RIGHTMOUSE', 'PRESS', m)
                    yield 0.03
                    send('RIGHTMOUSE', 'RELEASE', m)
                    yield 0.03
                send('LEFTMOUSE', 'RELEASE', m)
                yield 0.08
                if got == key:
                    here["at"] = m
                    return
        here["at"] = None

    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    for i in range(3):
        patch("P%d" % i, 100 * i)
    patch("Hole", 0, -100, hole=True)
    patch("Border", 100, -100)
    me = bpy.data.meshes.new("Mesh")
    me.from_pydata([((200 + x) * k, (y - 100) * k, 0) for x, y in ((0, 0), (60, 0), (60, 60), (0, 60))], [], [(0, 1, 2, 3)])
    bpy.context.scene.collection.objects.link(bpy.data.objects.new("Mesh", me))
    rv = region.data
    rv.view_perspective, rv.view_rotation = 'ORTHO', Quaternion((1, 0, 0, 0))
    rv.view_location, rv.view_distance = Vector((190 * k, -10 * k, 0)), 700 * k
    area.spaces.active.shading.type = 'SOLID'
    area.spaces.active.show_region_ui = True
    bpy.context.view_layer.update()
    yield 0.5
    side.active_panel_category = "Surfacing"
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.surfcore.pick_mode('INVOKE_DEFAULT', mode="OBJECT")
        bpy.ops.surfcore.shader_library()
    yield 1.0
    shot("1_panel")
    ok("the library is open", wm.surfcore_shader_panel)
    # ---- the sidebar's swatches
    pick("P0", "P1")
    xs, ys = (70,), range(side.height - 158, side.height // 2, -11)      # (below the category and the search)
    yield from find("metallic_silver", side, xs, ys)
    silver = here["at"]
    ok("a swatch in the sidebar can be dragged", silver is not None)
    if silver is None:
        return
    look("dragged a little and cancelled: nothing changes", {}, ["P0", "P1"])

    def told():
        ok("while dragging: the picked ones are marked", set(sd._state["names"]) == {"P0", "P1"} and sd._state["lines"] is not None, sd._state["names"])
        shot("2_drag")
    yield from drag(silver, spot(30), look=told)
    look("onto a picked one: all picked ones", {"P0": "Metallic Silver", "P1": "Metallic Silver"}, ["P0", "P1"])
    yield from step(bpy.ops.ed.undo)
    look("one undo", {}, ["P0", "P1"])
    yield from step(bpy.ops.ed.redo)
    look("redo", {"P0": "Metallic Silver", "P1": "Metallic Silver"}, ["P0", "P1"])
    yield from step(bpy.ops.ed.undo)
    yield from drag(silver, spot(230))
    look("onto one that is not picked: it alone, the pick stays", {"P2": "Metallic Silver"}, ["P0", "P1"])
    yield from step(bpy.ops.ed.undo)
    look("one undo again", {}, ["P0", "P1"])
    yield from drag(silver, spot(80))
    look("onto empty space", {}, ["P0", "P1"])
    yield from drag(silver, spot(30), end='RIGHTMOUSE')
    look("right click while dragging", {}, ["P0", "P1"])
    yield from drag(silver, spot(30, -70))
    look("into the hole of a trimmed surface", {}, ["P0", "P1"])
    yield from drag(silver, spot(5, -70))
    look("onto the trimmed surface", {"Hole": "Metallic Silver"}, ["P0", "P1"])
    yield from drag(silver, spot(230, -70))
    look("onto a mesh", {"Hole": "Metallic Silver", "Mesh": "Metallic Silver"}, ["P0", "P1"])
    yield from click(silver)
    want = dict.fromkeys(("Hole", "Mesh", "P0", "P1"), "Metallic Silver")
    look("a click on the swatch: the picked ones", want, ["P0", "P1"])
    yield from click(silver)
    look("the same swatch clicked again", want, ["P0", "P1"])
    yield from drag((silver[0], silver[1] - 26), spot(230))
    other = on().get("P2")
    ok("another swatch", other not in (None, "Metallic Silver") and picks() == {"P0", "P1"}, on())
    # ---- the category Grille (its two swatches stand where the first two of the other category stood)
    b4 = on()
    wm.surfcore_shader_category = "GRILLE"
    side.tag_redraw()
    yield 0.5
    shot("2_grille")
    yield from find("grille_honeycomb", side, xs, ys)
    ok("a swatch of the category Grille can be dragged", here["at"] is not None)
    if here["at"] is not None:
        yield from drag(here["at"], spot(230))
        ok("Honeycomb Grille onto one that is not picked", on() == {**b4, "P2": "Honeycomb Grille"} and picks() == {"P0", "P1"}, on(), picks())
        yield from step(bpy.ops.ed.undo)
        ok("Honeycomb Grille: one undo", on() == b4, on(), b4)
    wm.surfcore_shader_category = "PAINT_METALLIC"
    side.tag_redraw()
    yield 0.5
    # ---- a diagnostic shade is on; drawn by the border; the controls are on
    pick("Border")
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.surfcore.toggle_shade()
    pick()
    bpy.context.scene.surfcore_zebra = True
    yield 0.6
    yield from drag(silver, spot(130, -70))
    ok("onto a surface drawn by its border, with Zebra on", on().get("Border") == "Metallic Silver", on())
    d = root.display_child(bpy.data.objects["P0"])
    ok("Zebra is still shown", "Zebra" in d.material_slots[0].material.name, d.material_slots[0].material.name)
    bpy.context.scene.surfcore_zebra = False
    yield 0.6
    pick("P2")
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.surfcore.controls(show=True)
        bpy.ops.ed.undo_push(message="controls")
    yield 0.5
    print("mode with the controls on:", bpy.context.mode)
    was = on().get("P2")
    yield from drag(silver, spot(230, 40))
    ok("with the controls on", on().get("P2") == "Metallic Silver", on(), bpy.context.mode)
    yield from step(bpy.ops.ed.undo)
    ok("with the controls on: one undo", on().get("P2") == was, on(), was)
    if bpy.context.mode != 'OBJECT':
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.object.mode_set(mode='OBJECT')
        yield 0.4
    # ---- Apply Shaders (alias_check/SHADERS_2027.md)
    def radial(m, button, to):
        """Hold a button at m, go to one side of the radial menu, let go."""
        send('MOUSEMOVE', 'NOTHING', m)
        yield 0.15
        send(button, 'PRESS', m)
        yield 0.5
        for i in range(1, 6):
            send('MOUSEMOVE', 'NOTHING', (m[0] + to[0] * i / 5, m[1] + to[1] * i / 5))
            yield 0.06
        shot(f"4_radial_{button}_{to[0]}_{to[1]}")
        send(button, 'RELEASE', here["mouse"])
        yield 0.5

    def now():
        return bpy.context.scene.surfcore_shader
    UP, RIGHT, DOWN, LEFT = (0, 120), (160, 0), (0, -120), (-160, 0)
    bpy.context.scene.surfcore_shader = "chrome"
    pick("P0")
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.surfcore.apply_shaders('INVOKE_DEFAULT')
    yield 0.3
    first = on()
    ok("Apply Shaders: begins with nothing picked", picks() == set() and sd._state["handles"], picks())
    yield from click(spot(230))
    ok("Apply Shaders: a click", on().get("P2") == "Chrome" and picks() == set() and on()["P0"] == first["P0"], on(), picks())
    yield from drag(spot(-20, 80), spot(170, -15))
    ok("Apply Shaders: a box", on()["P0"] == on()["P1"] == "Chrome" and on()["Hole"] == "Metallic Silver" and picks() == set(), on(), picks())
    yield from radial(spot(5, -70), 'RIGHTMOUSE', UP)
    ok("Apply Shaders: right button, up: Make Material Active", sd._apply["step"] == "ACTIVE" and now() == "chrome", sd._apply, now())
    yield from click(spot(5, -70))
    ok("Apply Shaders: the clicked shader is the current one", now() == "metallic_silver" and sd._apply["step"] == "ASSIGN" and picks() == set(), now())
    yield from click(spot(30))
    ok("Apply Shaders: and is given on", on()["P0"] == "Metallic Silver" and on()["P1"] == "Chrome", on())
    # picked while the tool runs: the click picks or un-picks, then all that is picked gets it
    for o in ("P0", "P1"):
        bpy.data.objects[o].select_set(True)
    root.remember_selection(bpy.context.view_layer)
    bpy.context.scene.surfcore_shader = "copper"
    yield from click(spot(30))
    ok("Apply Shaders: a click on one of two picked ones: the other one", on()["P0"] == "Metallic Silver" and on()["P1"] == "Copper" and picks() == set(), on(), picks())
    bpy.data.objects["P1"].select_set(True)
    root.remember_selection(bpy.context.view_layer)
    bpy.context.scene.surfcore_shader = "chrome"
    yield from click(spot(80))
    ok("Apply Shaders: a click on nothing: what is picked", on()["P1"] == "Chrome" and picks() == set(), on(), picks())
    yield from radial(spot(130), 'MIDDLEMOUSE', RIGHT)
    ok("Apply Shaders: middle button, right: by Material", wm.surfcore_shader_by == "MATERIAL" and sd._apply["step"] == "ASSIGN", wm.surfcore_shader_by)
    bpy.context.scene.surfcore_shader = "copper"
    yield from click(spot(130))
    ok("Apply Shaders: by Material", on()["P1"] == on()["P2"] == "Copper" and on()["P0"] == "Metallic Silver", on())
    yield from step(bpy.ops.ed.undo)
    ok("Apply Shaders: one undo each, the tool goes on", on()["P1"] == on()["P2"] == "Chrome" and sd._state["handles"], on())
    yield from radial(spot(130), 'MIDDLEMOUSE', DOWN)
    ok("Apply Shaders: middle button, down: by Object", wm.surfcore_shader_by == "OBJECT", wm.surfcore_shader_by)
    yield from radial(spot(130), 'MIDDLEMOUSE', LEFT)
    ok("Apply Shaders: middle button, left: by Layer", wm.surfcore_shader_by == "LAYER", wm.surfcore_shader_by)
    yield from radial(spot(130), 'MIDDLEMOUSE', UP)
    ok("Apply Shaders: middle button, up: by Component", wm.surfcore_shader_by == "COMPONENT", wm.surfcore_shader_by)
    # the default shader made active
    yield from step(lambda: (sl.to_default([bpy.data.objects["P1"]]), bpy.ops.ed.undo_push(message="default")))
    yield from radial(spot(130), 'RIGHTMOUSE', UP)
    yield from click(spot(130))
    yield from click(spot(230))
    ok("Apply Shaders: the default shader is made active and assigned", now() == sl.NONE and "P1" not in on() and "P2" not in on(), now(), on())
    # Shader Edit Tool, New From Current
    b4, windows = on(), len(wm.windows)
    yield from radial(spot(130), 'RIGHTMOUSE', DOWN)
    yield from click(spot(30))
    yield 1.0
    ok("Apply Shaders: New From Current: a copy, current, on nothing, in the Shader Editor", now() == "=Metallic Silver#2" and on() == b4
       and sd._apply["step"] == "COPY" and len(wm.windows) == windows + 1, now(), on(), sd._apply, len(wm.windows))
    ed = next((w.screen.areas[0].spaces.active for w in wm.windows if w.parent is not None), None)
    ok("... the editor shows the copy", ed is not None and ed.edit_tree == bpy.data.materials["Metallic Silver#2"].node_tree)
    yield from radial(spot(130), 'RIGHTMOUSE', RIGHT)
    yield from click(spot(30))
    yield 0.6
    ok("Apply Shaders: Shader Edit Tool shows the clicked shader, makes it current and stays", sd._apply["step"] == "EDIT" and ed is not None
       and ed.edit_tree == bpy.data.materials["Metallic Silver"].node_tree and now() == "metallic_silver" and on() == b4, sd._apply, now())
    for w in [w for w in wm.windows if w.parent is not None]:
        with bpy.context.temp_override(window=w):
            bpy.ops.wm.window_close()
    yield 0.5
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.surfcore.pick_nothing('INVOKE_DEFAULT')
    yield 0.4
    send('MOUSEMOVE', 'NOTHING', spot(80))
    yield 0.4
    ok("Apply Shaders: Pick > Nothing ends it", not sd._state["handles"])
    # ---- the shelf
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.surfcore.shader_assets(add=True)
    ok("in the Asset Libraries after the button", sa.installed(bpy.context))
    yield 4.0
    shot("3_shelf")
    ok("the shelf is there", shelf.height > 20 and area.spaces.active.show_region_asset_shelf, shelf.height)
    pick("P0", "P1")
    before = on()
    a = (shelf.x + 130, shelf.y + shelf.height // 2)

    def told2():
        print("     from the shelf:", repr(sd._state["key"]), sd._state["names"])
        shot("4_shelf_drag")
    yield from drag(a, spot(130), look=told2)
    now = on()
    ok("from the shelf onto a picked one: all picked ones", now["P0"] == now["P1"] not in (before["P0"], before.get("P1"))
       and {n: m for n, m in now.items() if n not in ("P0", "P1")} == {n: m for n, m in before.items() if n not in ("P0", "P1")}
       and picks() == {"P0", "P1"}, now, picks())
    yield from step(bpy.ops.ed.undo)
    ok("from the shelf: one undo", on() == before, on(), before)
    yield from drag(a, spot(230))
    ok("from the shelf onto one that is not picked", on()["P2"] == now["P0"] and on()["P0"] == before["P0"] and picks() == {"P0", "P1"}, on(), picks())
    yield from click((a[0] + 90, a[1]))
    ok("a click in the shelf: the picked ones", on()["P0"] == on()["P1"] not in (before["P0"], before.get("P1")) and picks() == {"P0", "P1"}, on(), picks())
    # ---- Four Panes
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.screen.region_quadview()
    yield 0.8
    panes = [r for r in area.regions if r.type == 'WINDOW' and r.width > 50]
    ok("four panes", len(panes) == 4, len(panes))
    top = max(panes, key=lambda r: abs((r.data.view_rotation @ Vector((0, 0, 1))).z) - 1e-6 * r.x)
    for r in panes:
        r.data.view_location, r.data.view_distance = Vector((130 * k, -10 * k, 0)), 900 * k
    yield 0.5
    shot("5_panes")
    here["at"] = silver                                         # (the shelf has made the sidebar lower, its top is where it was)
    b4 = on()
    yield from drag(here["at"], spot(130, 30, top))
    shot("6_panes_done")
    ok("Four Panes: onto a picked one in the top view", on()["P0"] == on()["P1"] == "Metallic Silver" and picks() == {"P0", "P1"}, on(), b4)
    send('MOUSEMOVE', 'NOTHING', here["at"])
    yield 0.2
    yield from drag(here["at"], spot(230, 30, top), end='ESC')          # (last: after a simulated key the next drag is lost)
    ok("Esc while dragging", on()["P2"] == now["P0"] and not sd._state["handles"], on())
