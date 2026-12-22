# SPDX-License-Identifier: GPL-3.0-or-later
"""Construction > Point, Vector, Plane as click tools, after Alias 2027.1 (compared 2026-12-14).

Alias (Construction palette, ids CreatePoint, CreateLineSeg, CreatePlane):
  Point   "Select object / Use mouse or enter the point position (x,y,z) (ABS):"; a click or typed position makes
          Point#n; the tool stays on.
  Vector  "Set Origin: pick point or enter position (X Y Z) (ABS):", then "Adjust manipulator or select/enter end
          vector position (X Y Z) (ABS):"; makes Vector (with its origin point Point#n, deleted with it).
  Plane   modes View (default), Slice, 3 Pt, Geom, World; View: "Enter center position or geometry point (X Y Z)
          (ABS):", the plane InfinitePlane#n through the centre facing the view, with a manipulator and the buttons
          Next Plane / Set Construction Plane.
Here: the same inputs (a click with Alias' snaps: Alt grid, Ctrl point, Ctrl+Alt curve; Tab types x y z or
r dx dy dz), the objects named Point / Vector / InfinitePlane (Blender numbers them .001 ...). A vector is an arrow
empty whose Z axis runs from the origin to the end (its length the display size), as the other tools read vectors;
Alias' separate origin point is not made. The vector appears with its origin (8 mm along X), then its end is placed; a
click on a surface binds a point to it at its u, v (both in vecman.py). Plane has all five modes; a plane just made shows the manipulator and the
buttons Next Plane / Set Construction Plane (planeman.py).
"""
import json

import bpy
from bpy.props import EnumProperty, StringProperty
from mathutils import Matrix, Vector

PENDING = "sc_construct_pending"
NAMES = {"POINT": "Point", "VECTOR": "Vector", "PLANE": "InfinitePlane"}
PLANE_SIZE = 0.05                      # metres: the side of the plane's drawn square (Alias draws a small square)
POINT_SIZE = 0.003                     # the point's cross (Alias: a small asterisk)


def _pending(context):
    try:
        return json.loads(context.scene.get(PENDING, "") or "{}")
    except ValueError:
        return {}


def _set_pending(context, d):
    context.scene[PENDING] = json.dumps(d) if d else ""


def _need(context, kind):
    if kind == "PLANE" and context.scene.surfcore_plane_mode == "THREE_POINT":
        return 3
    if kind == "PLANE" and context.scene.surfcore_plane_mode == "SLICE":
        return 2
    return 1


def _units(context, metres):
    from .units import mm_per_unit
    return metres * 1000.0 / mm_per_unit(context.scene)


def quiet_image_gizmo(context):
    """Switch off Blender's cage gizmo for image empties in the 3D views: a plane is drawn as an image empty, and over
    the active one that gizmo takes the left button before any tool and shifts the drawn frame off the plane."""
    for win in context.window_manager.windows:
        for area in win.screen.areas:
            for sp in area.spaces:
                if sp.type == 'VIEW_3D' and sp.show_gizmo_empty_image:
                    sp.show_gizmo_empty_image = False


def _new(context, kind, M, size):
    if kind == "PLANE":
        quiet_image_gizmo(context)
    ob = bpy.data.objects.new(NAMES[kind], None)
    # a plane: an image empty without an image (a flat square frame, no scale needed)
    ob.empty_display_type = {"POINT": 'PLAIN_AXES', "VECTOR": 'SINGLE_ARROW', "PLANE": 'IMAGE'}[kind]
    ob.empty_display_size = size
    ob.matrix_world = M
    ob["sc_construction"] = kind
    context.collection.objects.link(ob)
    for o in context.selected_objects:
        o.select_set(False)
    ob.select_set(True)
    context.view_layer.objects.active = ob
    from . import remember_selection
    remember_selection(context.view_layer)
    return ob


def imported_point(context, name, p, coll):
    """A construction Point read from a file (no selection change: the import selects what it made)."""
    ob = bpy.data.objects.new(name, None)
    ob.empty_display_type = 'PLAIN_AXES'
    ob.empty_display_size = _units(context, POINT_SIZE)
    ob.matrix_world = Matrix.Translation(p)
    ob["sc_construction"] = "POINT"
    coll.objects.link(ob)
    return ob


def _frame(z, x_hint=None):
    """A rotation whose Z is z (and X as near x_hint as it can be)."""
    z = Vector(z).normalized()
    x = Vector(x_hint) if x_hint is not None else Vector((1.0, 0.0, 0.0))
    x = x - z * x.dot(z)
    if x.length < 1e-9:
        x = Vector((0.0, 1.0, 0.0)) if abs(z.x) > 0.9 else Vector((1.0, 0.0, 0.0))
        x = x - z * x.dot(z)
    x.normalize()
    y = z.cross(x)
    return Matrix((x, y, z)).transposed()


STRAIGHT_REF = (-1.0, -1.0, 1.0)      # Geom on a straight line: the normal is this direction's part across the line


def curve_frame(d1, d2, span=1.0):
    """Plane Geom on a curve (Alias 2027.1, 2026-12-16): X the tangent, Y the binormal, Z the principal normal turned
    round (away from the centre of curvature); on a straight line Z is the part of (-1, -1, 1) across it. d1, d2:
    the first two derivatives, span: the parameter range (a curve that turns less than 1e-6 rad over it is straight)."""
    T = Vector(d1).normalized()
    a = Vector(d2) - T * Vector(d2).dot(T)
    L = Vector(d1).length
    if L > 0 and a.length / L * abs(span) > 1e-6:
        z = -a
    else:
        r = Vector(STRAIGHT_REF)
        z = r - T * r.dot(T)
    return _frame(z, T)


def geom_frame(context, p, tol_mm=1.0):
    """Plane Geom: the frame (3 x 3, its Z the normal) at p of the geometry p lies on: a surface's tangent plane (X
    along U), else a curve's plane through its tangent and binormal (curve_frame). Raises ValueError when p is on
    neither (within tol_mm)."""
    import numpy as np
    from . import sc
    from .units import mm_per_unit
    tol = tol_mm / mm_per_unit(context.scene)
    best = None
    q = tuple(map(float, p))
    for ob in context.view_layer.objects:
        if ob.get("sc_display") or not ob.visible_get():
            continue
        try:
            if "sc_surface" in ob:
                from .surftools import surface_world
                S = surface_world(ob.name)
                u, v, d = sc.surface_closest(S, q)
                if best is None or d < best[0]:
                    n = sc.surface_eval(S, [(u, v)])[1][0]
                    best = (float(d), "surface", n, sc.surface_derivs(S, float(u), float(v), 1)[1][0])
            elif "sc_curve" in ob:
                from .curveedit import world
                C = world(ob)
                t, c = sc.curve_closest(C, q)
                d = float(np.linalg.norm(np.subtract(c, q)))
                if best is None or d < best[0] - 1e-12:
                    _p, d1, d2 = sc.curve_eval(C, float(t), 2)
                    best = (d, "curve", d1, d2, float(C[1][-1]) - float(C[1][0]))
        except (ValueError, KeyError, RuntimeError):
            continue
    if best is None or best[0] > tol or np.linalg.norm(best[2]) < 1e-15:
        raise ValueError("Geom: pick a point on a surface or a curve (Ctrl: point snap, Ctrl+Alt: curve snap)")
    if best[1] == "surface":
        return _frame(best[2], best[3])
    return curve_frame(best[2], best[3], best[4])


def world_normal(view_rot=None):
    """Plane World: the world XY plane, its axes the world axes, whatever the view (Alias 2027.1, 2026-12-15: from a
    perspective view 38 degrees above the horizon, from a level one looking along +Y and from the orthographic Front
    view looking along +X; alias_check/CONSTRUCTION_2027.md)."""
    return Vector((0.0, 0.0, 1.0))


def build(context, kind, pts, view_rot=None):
    """The construction object from its points (scene units): Point (one), Vector (origin, end), Plane (View: the
    centre, facing the view rotation view_rot (a quaternion; None = world XY); 3 Pt: three points). Raises
    ValueError for degenerate input."""
    P = [Vector(p) for p in pts]
    if kind == "POINT":
        return _new(context, kind, Matrix.Translation(P[0]), _units(context, POINT_SIZE))
    if kind == "VECTOR":
        d = P[1] - P[0]
        if d.length < 1e-9:
            raise ValueError("the end is the origin")
        M = _frame(d).to_4x4()
        M.translation = P[0]
        ob = _new(context, kind, M, d.length)
        from .vecman import set_length
        set_length(ob, d.length)                  # the true length: Blender keeps the display size within 0.0001 .. 1000
        return ob
    mode = context.scene.surfcore_plane_mode
    if len(P) == 3:
        n = (P[1] - P[0]).cross(P[2] - P[0])
        if n.length < 1e-12:
            raise ValueError("the three points lie on a line")
        M = _frame(n, P[1] - P[0]).to_4x4()
    elif len(P) == 2:                             # Slice: through the two points, along the view direction
        vd = view_rot.to_matrix().col[2] if view_rot is not None else Vector((0.0, 0.0, 1.0))
        n = (P[1] - P[0]).cross(vd)
        if n.length < 1e-12:
            raise ValueError("Slice: the two points lie along the view direction")
        M = _frame(n, P[1] - P[0]).to_4x4()
    elif mode == "WORLD":
        M = _frame(world_normal(view_rot)).to_4x4()
    elif mode == "GEOM":
        M = geom_frame(context, P[0]).to_4x4()
    else:
        M = view_rot.to_matrix().to_4x4() if view_rot is not None else Matrix.Identity(4)
    M.translation = P[0]
    return _new(context, kind, M, _units(context, PLANE_SIZE))


def add_point(context, kind, p, rv3d=None, hit=None):
    """One input point of the tool `kind`; returns the object once the last point is in, else None. A Vector is there
    from its first point on, the second one moves its end. hit: (surface, u, v) the point is bound to (Point, Vector)."""
    if kind == "VECTOR":
        from . import vecman
        ob, stage = vecman.state(context)
        if ob is not None and stage == "end":
            vecman.set_end(context, ob, p, hit)
            return ob
        a = Vector(p)
        ob = build(context, kind, [a, a + Vector((_units(context, vecman.START_LENGTH), 0.0, 0.0))])
        vecman.bind(ob, "origin", hit)
        vecman.begin(context, ob)
        return ob
    pend = _pending(context)
    if pend.get("kind") != kind or pend.get("mode") != context.scene.surfcore_plane_mode:
        pend = {"kind": kind, "mode": context.scene.surfcore_plane_mode, "pts": []}
    pend["pts"].append([float(x) for x in p])
    if len(pend["pts"]) < _need(context, kind):
        _set_pending(context, pend)
        return None
    _set_pending(context, None)
    ob = build(context, kind, pend["pts"], rv3d.view_rotation if rv3d is not None else None)
    if kind == "POINT" and hit is not None:              # Alias: a SrfPoint, at its u, v of the surface
        from . import vecman
        ob.name = "SrfPoint"
        vecman.bind(ob, "origin", hit)
    return ob


def last_point(context):
    pts = _pending(context).get("pts") or []
    return tuple(pts[-1]) if pts else None


class SURFCORE_OT_construct_click(bpy.types.Operator):
    """Construction: click the point (Alt: grid, Ctrl: point, Ctrl+Alt: curve)"""
    bl_idname = "surfcore.construct_click"
    bl_label = "Construction"
    bl_options = {'UNDO'}                # one input point: nothing to redo (no options window)
    kind: EnumProperty(items=[(k, v, "") for k, v in NAMES.items()], default="POINT", options={'HIDDEN'})

    def invoke(self, context, event):
        from . import planeman, vecman
        from .curves import snap
        if context.area is None or context.area.type != 'VIEW_3D':
            return {'PASS_THROUGH'}
        if self.kind == "PLANE" and planeman.modified(context) is not None:
            return planeman.press(self, context, event)
        if self.kind == "VECTOR" and vecman.state(context)[0] is not None:
            return vecman.press(self, context, event)
        if event.type != 'LEFTMOUSE':
            return {'CANCELLED'}
        if self.kind != "PLANE":
            p, hit = vecman.clicked(context, context.region, context.region_data,
                                    (event.mouse_region_x, event.mouse_region_y), event)
            return self._add(context, p, context.region_data, hit)
        p, _what = snap(context, context.region, context.region_data, (event.mouse_region_x, event.mouse_region_y),
                        event.alt, event.ctrl, spacing=context.scene.surfcore_curve.grid_spacing)
        return self._add(context, p, context.region_data)

    def modal(self, context, event):
        from . import planeman, vecman
        return (vecman if self.kind == "VECTOR" else planeman).modal(self, context, event)

    def _add(self, context, p, rv3d, hit=None):
        try:
            ob = add_point(context, self.kind, p, rv3d, hit)
        except ValueError as e:
            self.report({'WARNING'}, f"{NAMES[self.kind]}: {e}")
            return {'CANCELLED'}
        if ob is not None:
            if self.kind == "PLANE":
                from . import planeman
                planeman.begin(context, ob)
            self.report({'INFO'}, f"Construction: {ob.name}")
        return {'FINISHED'}


class SURFCORE_OT_construct_type(bpy.types.Operator):
    """Construction: type the point (x y z, or r dx dy dz relative to the last point)"""
    bl_idname = "surfcore.construct_type"
    bl_label = "Enter Point"
    bl_options = {'UNDO'}                # one input point: nothing to redo (no options window)
    kind: EnumProperty(items=[(k, v, "") for k, v in NAMES.items()], default="POINT", options={'HIDDEN'})
    text: StringProperty(name="x y z", description="x y z, or r dx dy dz for relative input")

    def invoke(self, context, event):
        self.text = ""
        self._rv3d = context.region_data
        return context.window_manager.invoke_props_dialog(self, title=prompt_line(context, self.kind))

    def draw(self, context):
        from . import vecman
        from .prompts import draw_typed
        draw_typed(self, "u v" if self.kind == "VECTOR" and vecman.wants_uv(context) else None)

    def execute(self, context):
        from . import planeman, vecman
        from .curves import _parse_point
        if self.kind == "VECTOR" and vecman.state(context)[0] is not None:
            try:
                vecman.typed(context, self.text)
            except ValueError as e:
                self.report({'WARNING'}, str(e))
                return {'CANCELLED'}
            return {'FINISHED'}
        mod = planeman.modified(context) if self.kind == "PLANE" else None
        try:
            if mod is not None:                       # Alias: "Modify plane or move point": the centre goes there
                p = _parse_point(self.text, mod.matrix_world.translation)
                planeman.unbind(mod)
                mod.matrix_world.translation = p
                return {'FINISHED'}
            p = _parse_point(self.text, last_point(context))
            ob = add_point(context, self.kind, p, getattr(self, "_rv3d", None) or context.region_data)
        except ValueError as e:
            self.report({'WARNING'}, str(e))
            return {'CANCELLED'}
        if ob is not None:
            if self.kind == "PLANE":
                planeman.begin(context, ob)
            self.report({'INFO'}, f"Construction: {ob.name}")
        return {'FINISHED'}


def prompt_line(context, kind):
    """Alias' prompts (2027.1)."""
    n = len(_pending(context).get("pts") or []) if _pending(context).get("kind") == kind else 0
    if kind == "POINT":
        return "Point: use the mouse or enter the point position (x y z)"
    if kind == "VECTOR":
        from . import vecman
        return vecman.prompt_line(context) or "Vector: set the origin: pick a point or enter its position (x y z)"
    from . import planeman
    if planeman.modified(context) is not None:
        on = planeman.on_curve(planeman.modified(context))
        if on is not None:
            return (f"Modify plane or move point: the centre lies on {on['curve']}: a drag slides it along the curve, Alt or a typed "
                    "position frees it; Enter: next plane")
        return ("Modify plane or move point: drag a circle (turn), square (stretch), arrow or the centre (move); click "
                "an axis' icon: that axis the normal; Enter: next plane")
    mode = context.scene.surfcore_plane_mode
    if mode == "THREE_POINT":
        return f"Plane (3 Pt): pick or enter point {n + 1} of 3 (x y z)"
    if mode == "SLICE":
        return f"Plane (Slice): pick or enter point {n + 1} of 2 (the plane runs through both along the view)"
    if mode == "WORLD":
        return "Plane (World): enter the center position or pick a point (x y z); the world XY plane"
    if mode == "GEOM":
        return ("Plane (Geom): pick a point on a surface (its tangent plane) or a curve (the plane through its tangent "
                "and binormal) (Ctrl: point snap)")
    return "Plane (View): enter the center position or pick a point (x y z)"


TOOL_KIND = {"surfcore.cons_point_tool": "POINT", "surfcore.cons_vector_tool": "VECTOR",
             "surfcore.cons_plane_tool": "PLANE"}


def prompt(context, idname):
    kind = TOOL_KIND.get(idname)
    if kind is None:
        return None
    return prompt_line(context, kind) + "   (Tab: type)   Alt: grid  Ctrl: point  Ctrl+Alt: curve"


def _plane_settings(context, layout, tool):
    from . import planeman
    if not planeman.draw_buttons(context, layout):           # Alias: the mode buttons or Next Plane / Set ...
        layout.prop(context.scene, "surfcore_plane_mode", expand=True)


def _tool(kind, idname, desc):
    km = tuple(("surfcore.construct_click", {"type": 'LEFTMOUSE', "value": 'PRESS', **m},
                {"properties": [("kind", kind)]})
               for m in ({}, {"alt": True}, {"ctrl": True}, {"ctrl": True, "alt": True})) + (
        ("surfcore.construct_type", {"type": 'TAB', "value": 'PRESS'}, {"properties": [("kind", kind)]}),
        ("surfcore.noop", {"type": 'MIDDLEMOUSE', "value": 'PRESS'}, None),
        ("surfcore.noop", {"type": 'RIGHTMOUSE', "value": 'PRESS'}, None))
    attrs = {"bl_space_type": 'VIEW_3D', "bl_context_mode": 'OBJECT', "bl_idname": idname,
             "bl_label": NAMES[kind] if kind != "PLANE" else "Plane", "bl_description": desc,
             "bl_icon": "ops.generic.cursor", "bl_widget": None, "bl_keymap": km}
    if kind == "VECTOR":
        from . import vecman
        attrs["draw_settings"] = staticmethod(vecman.draw_settings)
    if kind in ("PLANE", "VECTOR"):
        attrs.setdefault("draw_settings", staticmethod(_plane_settings))
        nxt = "surfcore.plane_next" if kind == "PLANE" else "surfcore.vector_next"
        attrs["bl_keymap"] = km[:-2] + tuple(                 # the centre moves with all three buttons, as Move
            ("surfcore.construct_click", {"type": b, "value": 'PRESS', **m}, {"properties": [("kind", kind)]})
            for b in ('MIDDLEMOUSE', 'RIGHTMOUSE') for m in ({}, {"alt": True}, {"ctrl": True},
                                                             {"ctrl": True, "alt": True})) + (
                                   (nxt, {"type": 'RET', "value": 'PRESS'}, None),
                                   (nxt, {"type": 'NUMPAD_ENTER', "value": 'PRESS'}, None))
    return type("SURFCORE_TL_cons_" + kind.lower(), (bpy.types.WorkSpaceTool,), attrs)


TOOLS = (
    _tool("POINT", "surfcore.cons_point_tool", "Click or type (Tab) a position: a construction point there"),
    _tool("VECTOR", "surfcore.cons_vector_tool", "Click or type the origin, then the end: a construction vector"),
    _tool("PLANE", "surfcore.cons_plane_tool",
          "View: click or type the centre: a construction plane facing the view; 3 Pt: three points"),
)
CLASSES = (SURFCORE_OT_construct_click, SURFCORE_OT_construct_type)


def register():
    bpy.types.Scene.surfcore_plane_mode = EnumProperty(
        name="Plane", default="VIEW",
        items=[("VIEW", "View", "The plane through the centre, facing the view (Alias' default)"),
               ("THREE_POINT", "3 Pt", "The plane through three points (origin at the first, X towards the second)"),
               ("SLICE", "Slice", "The plane through two points along the view direction (a cut seen edge-on)"),
               ("GEOM", "Geom", "At a point on a surface (its tangent plane) or a curve (through its tangent and binormal)"),
               ("WORLD", "World", "The world XY plane through the point, whatever the view (as Alias)")],
        description="Construction > Plane: Alias' plane modes")
    for c in CLASSES:
        bpy.utils.register_class(c)
    from . import planeman, vecman
    planeman.register()
    vecman.register()
    for t in TOOLS:
        bpy.utils.register_tool(t, separator=False, group=False)


def unregister():
    for t in reversed(TOOLS):
        try:
            bpy.utils.unregister_tool(t)
        except (RuntimeError, ValueError):
            pass
    from . import planeman, vecman
    vecman.unregister()
    planeman.unregister()
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
    if hasattr(bpy.types.Scene, "surfcore_plane_mode"):
        del bpy.types.Scene.surfcore_plane_mode
