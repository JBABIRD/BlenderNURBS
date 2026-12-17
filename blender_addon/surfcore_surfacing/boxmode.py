# SPDX-License-Identifier: GPL-3.0-or-later
"""Diagnostic Shade > Box Mode, after Alias 2027.

Alias' tool clip: "Shades the subdivision control cage in a flat default material. This shader is useful for
detecting surface quality problems such as odd-sized faces, zigzagging edge loops, or other surface
irregularities." Alias' defaults: Color (117, 117, 117), Transparency 0, Shading Mode Color, Edge Display off, Use Bands off,
Min / Max Angle 0 / 35, Line Thickness 1, subdivision objects only.

Blender's subdivision objects are meshes with a Subdivision Surface modifier: while Box Mode is on, their
subdivision is hidden in the viewport (the modifiers' viewport switch, put back after) and the control cage is drawn
over it (the meshes and their materials are not changed).

As measured in Alias 2027.1 (alias_check/BOX_MODE_2027.md): every face has one colour, lit by two lights fixed to the camera;
Edge Display gives every edge a band on both sides in the colour of the angle between its faces (ridges green - blue - violet,
valleys green - yellow - red), border edges black. Not as Alias: its bands fade to green inside the face (the fade was not
fitted; here one colour); faces with different edges in the two Angle Analysis modes (not measured); the two texture modes are left out.
"""
import json
import math

import bpy
import numpy as np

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


# Alias' two lights, fixed to the camera (x right, y up, z towards the eye), and their colours (alias_check/BOX_MODE_2027.md)
LIGHTS = ((np.array([-0.603, 0.620, 0.502]), np.array([0.910, 0.952, 1.001])),
          (np.array([0.823, 0.212, 0.526]), np.array([1.001, 0.986, 0.909])))
GREEN = (0, 255, 0)
VALLEY = ((0.0, 1 / 3, 1.0), (GREEN, (255, 255, 0), (255, 0, 0)))
RIDGE = ((0.0, 1 / 3, 2 / 3, 1.0), (GREEN, (0, 0, 255), (75, 0, 130), (148, 0, 211)))
VALLEY_BANDS = (GREEN, (255, 255, 0), (255, 128, 0), (255, 0, 0))
RIDGE_BANDS = (GREEN, (0, 0, 255), (75, 0, 130), (148, 0, 211))
STEPS = (0.2, 0.6, 1.0)


def light(n):
    """Alias' light on faces with the unit normals n in camera axes: factors for red, green, blue."""
    return sum(np.maximum(n @ d, 0.0)[:, None] * c[None, :] for d, c in LIGHTS)


def angle_colours(angle, low, high, bands):
    """Alias' edge colours (0 .. 1) of signed angles in degrees between two faces: valleys above 0, ridges below. low: edges with a
    smaller angle are green; high: the angle of the last colour."""
    a = np.asarray(angle, dtype=float)
    t = np.abs(a) / max(high, 1e-9)
    out = np.empty((len(a), 3))
    for side, ramp, steps in ((a >= 0.0, VALLEY, VALLEY_BANDS), (a < 0.0, RIDGE, RIDGE_BANDS)):
        if bands:
            out[side] = np.array(steps, dtype=float)[np.searchsorted(STEPS, t[side], side="right")]
        else:
            c = np.array(ramp[1], dtype=float)
            out[side] = np.stack([np.interp(t[side], ramp[0], c[:, k]) for k in range(3)], axis=1)
    out[np.abs(a) < low] = GREEN
    return out / 255.0


class Cage:
    """The cage as Blender shows it while the subdivision is hidden (with the object's other modifiers, e.g. a Mirror), in world
    space: V points, T triangles and TF their faces, N face normals, C face centres; per side of a face: L its two points, LF its
    face, A the signed angle to the face beyond it in degrees (a valley above 0), RIM: none there."""

    def __init__(self, o):
        me = o.data
        M = np.array(o.matrix_world)

        def get(seq, name, n, t):
            a = np.empty(n * len(seq), t)
            seq.foreach_get(name, a)
            return a.reshape(-1, n) if n > 1 else a
        self.V = get(me.vertices, "co", 3, np.float32).astype(float) @ M[:3, :3].T + M[:3, 3]
        me.calc_loop_triangles()
        self.T = get(me.loop_triangles, "vertices", 3, np.int32)
        self.TF = get(me.loop_triangles, "polygon_index", 1, np.int32)
        N = get(me.polygons, "normal", 3, np.float32).astype(float)
        if abs(np.linalg.det(M[:3, :3])) > 1e-300:
            N = N @ np.linalg.inv(M[:3, :3])
        self.N = N / np.maximum(np.linalg.norm(N, axis=1), 1e-300)[:, None]
        start, total = get(me.polygons, "loop_start", 1, np.int32), get(me.polygons, "loop_total", 1, np.int32)
        v, e = get(me.loops, "vertex_index", 1, np.int32), get(me.loops, "edge_index", 1, np.int32)
        self.LF = np.repeat(np.arange(len(start)), total)
        after = np.arange(len(v)) + 1
        after[start + total - 1] = start
        self.L = np.stack([v, v[after]], axis=1)
        self.C = np.zeros((len(start), 3))
        np.add.at(self.C, self.LF, self.V[v])
        self.C /= np.maximum(total, 1)[:, None]
        # the side of the same edge in another face
        order = np.argsort(e, kind="stable")
        first = np.r_[True, e[order][1:] != e[order][:-1]]
        n = np.diff(np.r_[np.flatnonzero(first), len(e)])
        s = np.flatnonzero(first)
        other = np.full(len(e), -1)
        two = s[n >= 2]
        other[order[two]], other[order[two + 1]] = order[two + 1], order[two]
        self.RIM = other < 0
        g = self.LF[np.where(self.RIM, 0, other)]
        n1, n2 = self.N[self.LF], self.N[g]
        a = np.degrees(np.arctan2(np.linalg.norm(np.cross(n1, n2), axis=1), np.einsum("ij,ij->i", n1, n2)))
        up = np.einsum("ij,ij->i", self.C[g] - self.V[self.L[:, 0]], n1)
        self.A = np.where(self.RIM, 0.0, np.where(up >= 0.0, a, -a))


def picture(cage, view, proj, size, opts):
    """What is drawn of a cage: (triangle corners, colours), (the same of the edge bands). view, proj: 4 x 4; size: the region in
    pixels; opts: the settings by name (color, mode, edges, thickness, bands, low, high). A face seen from behind is lit as from
    the front (not measured in Alias)."""
    n = cage.N @ view[:3, :3].T
    n /= np.maximum(np.linalg.norm(n, axis=1), 1e-300)[:, None]
    c = cage.C @ view[:3, :3].T + view[:3, 3]
    away = n[:, 2] < 0.0 if proj[3, 3] else np.einsum("ij,ij->i", n, c) > 0.0
    lit = light(np.where(away[:, None], -n, n))
    mode = opts["mode"]
    corners, face = cage.V[cage.T], cage.TF
    if mode in {"FACE_ANGLE", "EDGE_ANGLE"}:
        edge = angle_colours(cage.A, opts["low"], opts["high"], opts["bands"])
        if mode == "EDGE_ANGLE":               # every side's colour over its part of the face (mixed faces not measured)
            corners = np.stack([cage.V[cage.L[:, 0]], cage.V[cage.L[:, 1]], cage.C[cage.LF]], axis=1)
            face, base = cage.LF, edge
        else:                                  # the colour of the face's sharpest side (mixed faces not measured)
            worst = np.zeros(len(cage.N), np.int64)
            order = np.argsort(np.abs(cage.A), kind="stable")
            worst[cage.LF[order]] = order
            base = edge[worst][face]
    elif mode == "FACE_NORMAL":
        base = np.abs(cage.N)[face]
    elif mode == "VIEW_NORMAL":
        base = np.abs(n)[face]
    else:
        base = np.tile(np.asarray(opts["color"], dtype=float), (len(face), 1))
    faces = corners, np.minimum(base * lit[face], 1.0)
    if not opts["edges"] or mode == "EDGE_ANGLE":
        return faces, None
    # a band inside every side of every face, `thickness` pixels wide on the screen, mitred at the corners
    H = proj @ view

    def seen(P):
        q = np.c_[P, np.ones(len(P))] @ H.T
        w = np.where(q[:, 3] > 1e-12, q[:, 3], np.nan)
        return q[:, :2] / w[:, None] * 0.5 * np.asarray(size, dtype=float)
    a, b, m = cage.V[cage.L[:, 0]], cage.V[cage.L[:, 1]], cage.C[cage.LF]
    pa, pb, pm = seen(a), seen(b), seen(m)
    d = pb - pa
    far = np.abs(d[:, 0] * (pm - pa)[:, 1] - d[:, 1] * (pm - pa)[:, 0]) / np.maximum(np.linalg.norm(d, axis=1), 1e-9)
    s = np.nan_to_num(np.minimum(opts["thickness"] / np.maximum(far, 1e-9), 1.0), nan=0.1)[:, None]
    a2, b2 = a + (m - a) * s, b + (m - b) * s
    col = np.minimum(angle_colours(cage.A, opts["low"], opts["high"], opts["bands"]) * lit[cage.LF], 1.0)
    col[cage.RIM] = 0.0
    return faces, (np.concatenate([np.stack([a, b, b2], axis=1), np.stack([a, b2, a2], axis=1)]), np.concatenate([col, col]))


def settings(scene):
    return {"color": tuple(scene.surfcore_boxmode_color), "mode": scene.surfcore_boxmode_mode, "edges": scene.surfcore_boxmode_edges,
            "thickness": scene.surfcore_boxmode_line_thickness, "bands": scene.surfcore_boxmode_bands,
            "low": math.degrees(scene.surfcore_boxmode_min_angle), "high": math.degrees(scene.surfcore_boxmode_max_angle)}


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
    dg = bpy.context.evaluated_depsgraph_get()
    view, old = gpu.matrix.get_model_view_matrix(), gpu.matrix.get_projection_matrix()
    opts, size = settings(scene), gpu.state.viewport_get()[2:]
    alpha = 1.0 - scene.surfcore_boxmode_transparency
    layers = [[], []]                           # the faces, the edge bands
    for name in saved:
        o = scene.objects.get(name)
        if o is None or o.type != 'MESH' or not o.visible_get():
            continue
        ev = o.evaluated_get(dg)
        if len(ev.data.polygons):
            for into, part in zip(layers, picture(Cage(ev), np.array(view), np.array(old), size, opts)):
                if part is not None:
                    into.append(part)
    if not layers[0]:
        return
    gpu.state.depth_test_set('LESS_EQUAL')
    gpu.state.blend_set('ALPHA')
    try:
        sh = gpu.shader.from_builtin('SMOOTH_COLOR')
        for k, parts in enumerate(layers):
            if not parts:
                continue
            near = old.copy()                   # a hair in front of the cage Blender draws itself at the same place
            near[2] = old[2] - (k + 1) * 1e-6 * old[3]
            gpu.matrix.load_projection_matrix(near)
            P = np.concatenate([p for p, _c in parts]).reshape(-1, 3).astype(np.float32)
            C = np.repeat(np.concatenate([c for _p, c in parts]), 3, axis=0)
            C = np.c_[C, np.full(len(C), alpha)].astype(np.float32)
            batch_for_shader(sh, 'TRIS', {"pos": P, "color": C}).draw(sh)
    finally:
        gpu.matrix.load_projection_matrix(old)
        gpu.state.blend_set('NONE')
        gpu.state.depth_test_set('NONE')


def draw_settings(box, scene):
    """The shade's settings under its switch (palette), greyed out as in Alias."""
    box.prop(scene, "surfcore_boxmode_mode")
    row = box.row()
    row.enabled = scene.surfcore_boxmode_mode == "COLOR"
    row.prop(scene, "surfcore_boxmode_color")
    box.prop(scene, "surfcore_boxmode_transparency")
    angles = scene.surfcore_boxmode_mode in {"FACE_ANGLE", "EDGE_ANGLE"}
    row = box.row()
    row.enabled = scene.surfcore_boxmode_mode != "EDGE_ANGLE"
    row.prop(scene, "surfcore_boxmode_edges")
    sub = row.row()
    sub.enabled = scene.surfcore_boxmode_edges
    sub.prop(scene, "surfcore_boxmode_line_thickness", text="Thickness")
    col = box.column()
    col.enabled = scene.surfcore_boxmode_edges or angles
    col.prop(scene, "surfcore_boxmode_bands")
    col.prop(scene, "surfcore_boxmode_min_angle")
    col.prop(scene, "surfcore_boxmode_max_angle")


PROPS = ("surfcore_boxmode", "surfcore_boxmode_color", "surfcore_boxmode_transparency", "surfcore_boxmode_edges",
         "surfcore_boxmode_line_thickness", "surfcore_boxmode_mode", "surfcore_boxmode_bands", "surfcore_boxmode_min_angle",
         "surfcore_boxmode_max_angle")
MODES = (("COLOR", "Color", "The Color, lit"), ("FACE_NORMAL", "Face Normal", "The size of the face normal's X, Y, Z as red, green, blue"),
         ("VIEW_NORMAL", "View Normal", "The same for the normal as seen from the camera"),
         ("FACE_ANGLE", "Face Angle Analysis", "Faces coloured by the angle to the faces beside them"),
         ("EDGE_ANGLE", "Edge Angle Analysis", "Every side of a face coloured by the angle over it"))


def register():
    global _handle
    S = bpy.types.Scene
    S.surfcore_boxmode = bpy.props.BoolProperty(
        name="Box Mode", default=False, update=on_toggle,
        description="Diagnostic Shade > Box Mode (Alias): the subdivision objects' control cages shaded flat")
    S.surfcore_boxmode_color = bpy.props.FloatVectorProperty(
        name="Color", subtype='COLOR_GAMMA', size=3, min=0.0, max=1.0, default=(117 / 255, 117 / 255, 117 / 255),
        update=lambda s, c: _redraw(), description="Alias: (117, 117, 117)")
    S.surfcore_boxmode_transparency = bpy.props.FloatProperty(name="Transparency", default=0.0, min=0.0, max=1.0,
                                                              update=lambda s, c: _redraw(), description="Alias: 0")
    S.surfcore_boxmode_edges = bpy.props.BoolProperty(name="Edge Display", default=False, update=lambda s, c: _redraw(),
        description="A band along the cage's edges, coloured by the angle between the two faces: ridges green - blue - violet, valleys "
                    "green - yellow - red, border edges black (Alias: off)")
    S.surfcore_boxmode_mode = bpy.props.EnumProperty(name="Shading Mode", items=MODES, default="COLOR", update=lambda s, c: _redraw(),
                                                     description="What the faces' colour shows (Alias: Color)")
    S.surfcore_boxmode_bands = bpy.props.BoolProperty(name="Use Bands", default=False, update=lambda s, c: _redraw(),
                                                      description="Steps of colour at 20, 60 and 100 % of Max Angle (Alias: off)")
    S.surfcore_boxmode_min_angle = bpy.props.FloatProperty(
        name="Min Angle", default=0.0, min=0.0, max=math.pi, subtype='ANGLE', update=lambda s, c: _redraw(),
        description="Edges with a smaller angle are green (Alias: 0)")
    S.surfcore_boxmode_max_angle = bpy.props.FloatProperty(
        name="Max Angle", default=math.radians(35), min=math.radians(0.01), max=math.pi, subtype='ANGLE', update=lambda s, c: _redraw(),
        description="The angle at the end of the colours (Alias: 35 degrees)")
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
