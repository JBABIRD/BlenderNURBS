# SPDX-License-Identifier: GPL-3.0-or-later
"""Shaders of the Shader Library after saving and opening a file, and after what Blender's own commands do to objects and materials:

    python dev/run_checks.py --both --script dev/shader_reload.py"""
import os
import sys
import tempfile

import bpy

sl, sn, sa, cad = (sys.modules[M + n] for n in (".shaderlib", ".shadernodes", ".shaderassets", ".cadio"))
go = bpy.ops.surfcore
k = 0.001 / bpy.context.scene.unit_settings.scale_length


def ok(what, good, *info):
    print("ok  " if good else "FAIL", what, *([] if good else info))


def patch(name, x):
    o = root.create_cage(name, (1, 1, [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], 2, 2,
                                [((x + 60 * a) * k, 60 * b * k, 0.0) for a in (0, 1) for b in (0, 1)], None), [bpy.context.scene.collection])
    root.rebuild_display(o)
    return o


def pick(*obs):
    bpy.ops.object.select_all(action='DESELECT')
    for o in obs:
        o.select_set(True)
        bpy.context.view_layer.objects.active = o
    bpy.context.view_layer.update()
    root.remember_selection(bpy.context.view_layer)


def on(name):
    m = sl.shader_on(bpy.data.objects[name])
    return m.name if m is not None else None


for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
for m in list(bpy.data.materials):
    bpy.data.materials.remove(m)
a, b, c, g, z = (patch(n, x) for n, x in (("A", 0), ("B", 100), ("C", 200), ("G", 300), ("Z", 400)))
pick(g)
go.shader_assign(shader="grille_honeycomb")
sl.shader_on(g).node_tree.nodes["Honeycomb"].inputs["Cell Size"].default_value = 17.0
pick(z)
go.shader_assign(shader="zebra_stripes")
pick(a, b)
go.shader_assign(shader="leather_tan")
pick(c)
go.shader_assign(shader="chrome")
go.shader_duplicate()
go.shader_assign()
sn.color_socket(sl.shader_on(a)).default_value = (0.1, 0.2, 0.3, 1.0)
sl.shader_on(a).name = "Seat"
pick(b)
bpy.ops.object.duplicate()
bpy.context.view_layer.update()
new = next(o for o in bpy.context.selected_objects if root.is_surface(o) and o != b).name
ok("a copy (Shift+D) has the shader", on(new) == "Seat", on(new))
bpy.data.objects["B"].name = "Beta"
bpy.context.view_layer.update()
ok("renamed surface", on("Beta") == "Seat")
go.clean_up()
ok("after Clean Up", on("A") == "Seat" and on("C") == "Chrome#2", on("A"), on("C"))
bpy.context.scene.surfcore_zebra = True
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    f = os.path.join(tmp, "t.blend")
    bpy.ops.wm.save_as_mainfile(filepath=f)
    bpy.ops.wm.open_mainfile(filepath=f)
    root.remember_selection(bpy.context.view_layer)
    ok("opened again, under Zebra", on("A") == on("Beta") == "Seat" and on("C") == "Chrome#2", on("A"), on("Beta"), on("C"))
    bpy.context.scene.surfcore_zebra = False
    bpy.context.view_layer.update()
    shown = root.display_child(bpy.data.objects["A"]).material_slots[0].material.name
    ok("Zebra off: shown", shown == "Seat", shown)
    m = sl.material_of("leather_tan")
    ok("the library's shader in the opened file: the edited one, no second", m.name == "Seat" and abs(sn.color_socket(m).default_value[1] - 0.2) < 1e-6
       and sum(x.get("sc_shader") == "leather_tan" for x in bpy.data.materials) == 1, m.name)
    m = sl.shader_on(bpy.data.objects["G"])
    ok("Honeycomb Grille: its openings and the changed size kept, in this scene's millimetres", m.get("sc_shader") == "grille_honeycomb"
       and m.surface_render_method == 'DITHERED' and m.use_transparent_shadow
       and next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED').inputs["Alpha"].is_linked
       and m.node_tree.nodes["Honeycomb"].inputs["Cell Size"].default_value == 17.0
       and all(abs(x.outputs[0].default_value * k - 1) < 1e-5 for x in sn.unit_nodes(bpy.data)), m.name)
    ok("Zebra Stripes is a shader, the shade Zebra leaves it alone", on("Z") == "Zebra Stripes"
       and root.display_child(bpy.data.objects["Z"]).material_slots[0].material.name == "Zebra Stripes", on("Z"))
    ok("current shader kept", sl.current(bpy.context.scene) == "=Chrome#2", bpy.context.scene.surfcore_shader)
    col, name = cad.object_color(bpy.data.objects["A"])
    ok("export: colour and name", name == "Seat" and abs(col[0] - cad.linear_to_srgb(0.1)) < 1e-4, col, name)
    # what Blender's Asset Browser runs at a drop: the material onto the object (its display) under the mouse
    lib = os.path.join(tmp, "lib")
    os.makedirs(lib)
    sa.write(lib)
    with bpy.data.libraries.load(os.path.join(lib, sa.BLEND), assets_only=True) as (_src, dst):
        dst.materials = ["Copper"]
    A = bpy.data.objects["A"]
    disp = root.display_child(A)
    disp.material_slots[0].material = dst.materials[0]
    root.rebuild_display(A)
    ok("a material dropped by Blender stays after a rebuild", on("A") == "Copper", on("A"))
    # the material without the add-on: nothing in it that Blender itself does not have
    kinds = {n.bl_idname for g in [m.node_tree for m in bpy.data.materials if "sc_shader" in m] + [g for g in bpy.data.node_groups] for n in g.nodes}
    ok("only Blender's own nodes", all(n.startswith(("ShaderNode", "NodeGroup", "NodeReroute", "NodeFrame")) for n in kinds) and "ShaderNodeScript" not in kinds,
       sorted(kinds))
