# SPDX-License-Identifier: GPL-3.0-or-later
"""Diagnostic Shade > Box Mode, after Alias 2027.

Alias' tool clip: "Shades the subdivision control cage in a flat default material. This shader is useful for
detecting surface quality problems such as odd-sized faces, zigzagging edge loops, or other surface
irregularities." Alias' settings: Color (117, 117, 117), Transparency 0, Show Edges off, Line Thickness 1, subdivision
objects only.

Blender's subdivision objects are meshes with a Subdivision Surface modifier: while Box Mode is on, their
subdivision is hidden in the viewport (the modifiers' viewport switch, put back after) and the control cage is drawn
flat in Color (an overlay: the meshes and their materials are not changed), with its edges when Show Edges is on.
"""
import json

import bpy

SAVED_KEY = "sc_boxmode_saved"            # scene: {object: [modifier names whose viewport display was on]}


def active(scene):
    return getattr(scene, "surfcore_boxmode", False)


def subdiv_objects(scene):
    return [o for o in scene.objects if o.type == 'MESH' and any(m.type == 'SUBSURF' for m in o.modifiers)]


def _hide(scene):
    saved = {}
    for o in subdiv_objects(scene):
        names = [m.name for m in o.modifiers if m.type == 'SUBSURF' and m.show_viewport]
        for n in names:
            o.modifiers[n].show_viewport = False
        if names:
            saved[o.name] = names
    scene[SAVED_KEY] = json.dumps(saved)


def _restore(scene):
    try:
        saved = json.loads(scene.get(SAVED_KEY, "{}"))
    except ValueError:
        saved = {}
    for name, mods in saved.items():
        o = scene.objects.get(name)
        if o is None:
            continue
        for n in mods:
            m = o.modifiers.get(n)
            if m is not None:
                m.show_viewport = True
    if SAVED_KEY in scene:
        del scene[SAVED_KEY]


def on_toggle(self, context):
    scene = context.scene
    if active(scene):
        from . import shades_off
        shades_off(scene, "surfcore_boxmode")             # one diagnostic shade at a time, as Alias
        _hide(scene)
    else:
        _restore(scene)
    _redraw()


def _redraw():
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


_handle = None


def _draw():
    scene = bpy.context.scene
    if not active(scene):
        return
    import gpu
    from gpu_extras.batch import batch_for_shader
    try:
        saved = json.loads(scene.get(SAVED_KEY, "{}"))
    except ValueError:
        return
    col = (*scene.surfcore_boxmode_color, 1.0 - scene.surfcore_boxmode_transparency)
    tris, lines = [], []
    for name in saved:
        o = scene.objects.get(name)
        if o is None or o.type != 'MESH' or not o.visible_get():
            continue
        me = o.data
        M = o.matrix_world
        V = [tuple(M @ v.co) for v in me.vertices]
        me.calc_loop_triangles()
        for t in me.loop_triangles:
            tris += [V[i] for i in t.vertices]
        if scene.surfcore_boxmode_edges:
            for e in me.edges:
                lines += [V[e.vertices[0]], V[e.vertices[1]]]
    if not tris:
        return
    gpu.state.depth_test_set('LESS_EQUAL')
    gpu.state.blend_set('ALPHA')
    sh = gpu.shader.from_builtin('UNIFORM_COLOR')
    sh.uniform_float("color", col)
    batch_for_shader(sh, 'TRIS', {"pos": tris}).draw(sh)
    if lines:
        ls = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
        ls.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
        ls.uniform_float("lineWidth", scene.surfcore_boxmode_line_thickness)
        ls.uniform_float("color", (0.0, 0.0, 0.0, 1.0))
        batch_for_shader(ls, 'LINES', {"pos": lines}).draw(ls)
    gpu.state.blend_set('NONE')
    gpu.state.depth_test_set('NONE')


PROPS = ("surfcore_boxmode", "surfcore_boxmode_color", "surfcore_boxmode_transparency", "surfcore_boxmode_edges",
         "surfcore_boxmode_line_thickness")


def register():
    global _handle
    S = bpy.types.Scene
    S.surfcore_boxmode = bpy.props.BoolProperty(
        name="Box Mode", default=False, update=on_toggle,
        description="Diagnostic Shade > Box Mode (Alias): the subdivision objects' control cages shaded flat")
    S.surfcore_boxmode_color = bpy.props.FloatVectorProperty(
        name="Color", subtype='COLOR', size=3, min=0.0, max=1.0, default=(117 / 255, 117 / 255, 117 / 255),
        update=lambda s, c: _redraw(), description="Alias: (117, 117, 117)")
    S.surfcore_boxmode_transparency = bpy.props.FloatProperty(name="Transparency", default=0.0, min=0.0, max=1.0,
                                                              update=lambda s, c: _redraw(), description="Alias: 0")
    S.surfcore_boxmode_edges = bpy.props.BoolProperty(name="Show Edges", default=False,
                                                      update=lambda s, c: _redraw(), description="Alias: off")
    S.surfcore_boxmode_line_thickness = bpy.props.FloatProperty(name="Line Thickness", default=1.0, min=0.5,
                                                                max=10.0, update=lambda s, c: _redraw(),
                                                                description="Alias: 1")
    _handle = bpy.types.SpaceView3D.draw_handler_add(_draw, (), 'WINDOW', 'POST_VIEW')


def unregister():
    global _handle
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, 'WINDOW')
        _handle = None
    S = bpy.types.Scene
    for p in PROPS:
        if hasattr(S, p):
            delattr(S, p)
