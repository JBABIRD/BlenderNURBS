# SPDX-License-Identifier: GPL-3.0-or-later
"""Pick tools and display commands in the style of a Class-A surfacing workflow.

Pick tool mouse convention (while the "Pick" tool is active):
    click            pick only this (everything else is deselected)
    Ctrl + click     add to the selection
    click on empty   deselect everything
    drag / Ctrl+drag the same with a box
    middle click     add          right click   remove
What gets picked depends on the pick mode (scene.surfcore_pick_mode):
    OBJECT, CURVES, SURFACES, TEMPLATE  -> whole objects (object mode)
    CV                                  -> control points (edit mode)
    HULL                                -> whole rows/columns of control points (edit mode)
Shaded surfaces are picked by clicking anywhere on them (the click is mapped
from the displayed surface to its control-point cage).
"""
import json

import bmesh
import numpy as np
import bpy
from bpy.props import BoolProperty, EnumProperty, FloatVectorProperty
from bpy_extras import view3d_utils
from mathutils import Vector

PICK_MODES = [
    ("OBJECT", "Object", "Pick whole objects of any type"),
    ("CURVES", "Curves", "Pick curve objects only"),
    ("SURFACES", "Surfaces", "Pick surfaces only"),
    ("TEMPLATE", "Template", "Pick templated (reference) objects only"),
    ("CV", "CV", "Pick control points"),
    ("HULL", "Hull", "Pick whole hull lines (rows or columns of control points)"),
    ("CHAIN", "Chain", "Pick Chain: a surface and every surface reached over edges within the G0/G1 tolerances"),
    ("EDGE", "Edge", "Pick surface edges (for Round and Multi-Surface Draft); picked edges are drawn yellow"),
    ("COS", "Curve on Surface", "Pick curves on surface only"),
    ("LOCATOR", "Locator", "Pick locators (distance, angle, radius ...) only"),
]
TEMPLATE_KEY = "sc_template"
PICK_RADIUS_PX = 12.0


def _api():
    from . import (CV_KEY, DISPLAY_KEY, SURF_KEY, cage_points, controls_on, is_surface, set_cage_points,
                   set_controls, surf_def)
    return dict(CV_KEY=CV_KEY, DISPLAY_KEY=DISPLAY_KEY, SURF_KEY=SURF_KEY, cage_points=cage_points,
                controls_on=controls_on, is_surface=is_surface, set_cage_points=set_cage_points,
                set_controls=set_controls, surf_def=surf_def)


def owner(ob):
    """The pickable object for `ob` (a displayed surface maps to its cage)."""
    if ob is not None and ob.get("sc_display") and ob.parent is not None:
        return ob.parent
    return ob


def top_group(ob):
    """The outermost Alias group (an imported file or IGES group: an empty with sc_group) holding `ob`."""
    g, p = None, ob.parent if ob is not None else None
    while p is not None:
        if p.get("sc_group"):
            g = p
        p = p.parent
    return g


def group_members(g):
    """A group and everything in it that can be picked (display children follow their owners)."""
    return [c for c in g.children_recursive if not c.get("sc_display") and c.visible_get()] + [g]


def is_templated(ob):
    return bool(ob.get(TEMPLATE_KEY))


def matches(ob, mode):
    api = _api()
    if ob.get(api["DISPLAY_KEY"]):
        return False
    if mode == "TEMPLATE":
        return is_templated(ob)
    if is_templated(ob):
        return False
    if mode == "CURVES":
        from .curves import is_sc_curve
        return ob.type == 'CURVE' or is_sc_curve(ob)
    if mode == "SURFACES":
        return api["is_surface"](ob)
    if mode == "COS":
        from .curves import is_sc_curve
        return is_sc_curve(ob) and "sc_cos" in ob
    if mode == "LOCATOR":
        return "sc_locator" in ob
    return ob.type in {'MESH', 'CURVE', 'SURFACE', 'EMPTY', 'LIGHT', 'CAMERA'}


def _screen(region, rv3d, co):
    return view3d_utils.location_3d_to_region_2d(region, rv3d, co)


def _seg_dist(p, a, b):
    ab = b - a
    t = 0.0 if ab.length_squared == 0 else max(0.0, min(1.0, (p - a).dot(ab) / ab.length_squared))
    return (a + ab * t - p).length


def pick_object_at(context, mouse, mode):
    """Closest pickable object under the mouse, or None."""
    region, rv3d = context.region, context.region_data
    depsgraph = context.evaluated_depsgraph_get()
    origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, mouse)
    direction = view3d_utils.region_2d_to_vector_3d(region, rv3d, mouse)
    best, best_d = None, PICK_RADIUS_PX
    # 1. shaded geometry under the cursor (surfaces through their display mesh)
    hit, _loc, _n, _i, hob, _m = context.scene.ray_cast(depsgraph, origin, direction)
    if hit:
        o = owner(hob.original if hasattr(hob, "original") else hob)
        if o is not None and matches(o, mode) and o.visible_get():
            return o
    # 2. wires and curves: nearest edge in screen space
    mpos = Vector(mouse)
    from .curves import is_sc_curve
    for ob in context.visible_objects:
        if ob.type not in {'MESH', 'CURVE'}:
            continue
        target = owner(ob)
        if ob is not target:
            # a displayed curve counts as its curve object; displayed surfaces were ray cast above
            if not is_sc_curve(target) or ob.data.polygons:
                continue
        elif is_sc_curve(ob):
            continue                        # pick a curve by the curve, not by its hull
        if not matches(target, mode):
            continue
        ev = ob.evaluated_get(depsgraph)
        try:
            me = ev.to_mesh()
        except RuntimeError:
            continue
        try:
            mw = ob.matrix_world
            pts = [_screen(region, rv3d, mw @ v.co) for v in me.vertices]
            for e in me.edges:
                a, b = pts[e.vertices[0]], pts[e.vertices[1]]
                if a is None or b is None:
                    continue
                d = _seg_dist(mpos, a, b)
                if d < best_d:
                    best, best_d = target, d
            if not me.edges:
                for p in pts:
                    if p is not None and (p - mpos).length < best_d:
                        best, best_d = target, (p - mpos).length
        finally:
            ev.to_mesh_clear()
    # 3. locators: their points on screen
    if mode in ("OBJECT", "LOCATOR"):
        import json as _json
        for ob in context.visible_objects:
            if "sc_locator" not in ob:
                continue
            try:
                pts = _json.loads(ob["sc_locator"])["pts"]
            except (ValueError, KeyError):
                continue
            for p in pts:
                s = _screen(region, rv3d, Vector(p))
                if s is not None and (s - mpos).length < best_d:
                    best, best_d = ob, (s - mpos).length
    return best


def apply_pick(context, obs, how):
    _apply_pick(context, obs, how)
    if how != "REMOVE":
        from .surftools import note_picked
        note_picked(obs)
    from . import sync_display_selection
    sync_display_selection(context.view_layer)


def _apply_pick(context, obs, how):
    if how == "REPLACE":
        for o in context.selected_objects:
            if o not in obs:
                o.select_set(False)
        for ob in obs:
            ob.select_set(True)
        if obs:
            context.view_layer.objects.active = obs[-1]
        return
    for ob in obs:
        if how == "REMOVE":
            ob.select_set(False)
        elif how == "ADD":
            ob.select_set(True)
        else:
            ob.select_set(not ob.select_get())
    on = [o for o in obs if o.select_get()]
    if on:
        context.view_layer.objects.active = on[-1]


def hull_line_at(context, mouse):
    """(object, list of vertex indices) of the hull line nearest the mouse, in edit mode."""
    api = _api()
    region, rv3d = context.region, context.region_data
    mpos = Vector(mouse)
    best, best_d = None, PICK_RADIUS_PX
    for ob in context.objects_in_mode:
        if not api["is_surface"](ob):
            continue
        d = api["surf_def"](ob)
        nu, nv = d["nu"], d["nv"]
        bm = bmesh.from_edit_mesh(ob.data)
        bm.verts.ensure_lookup_table()
        mw = ob.matrix_world
        pts = [_screen(region, rv3d, mw @ v.co) for v in bm.verts]
        for i in range(nu):
            for j in range(nv):
                a = pts[i * nv + j]
                if a is None:
                    continue
                if j + 1 < nv and pts[i * nv + j + 1] is not None:      # segment along v -> row i
                    dd = _seg_dist(mpos, a, pts[i * nv + j + 1])
                    if dd < best_d:
                        best, best_d = (ob, [i * nv + k for k in range(nv)]), dd
                if i + 1 < nu and pts[(i + 1) * nv + j] is not None:    # segment along u -> column j
                    dd = _seg_dist(mpos, a, pts[(i + 1) * nv + j])
                    if dd < best_d:
                        best, best_d = (ob, [k * nv + j for k in range(nu)]), dd
    return best


# --------------------------------------------------------------------------- pick operators

class SURFCORE_OT_pick_click(bpy.types.Operator):
    """Pick under the mouse: toggle, add or remove, according to the current pick mode"""
    bl_idname = "surfcore.pick_click"
    bl_label = "Pick"
    bl_options = {'REGISTER', 'UNDO'}

    how: EnumProperty(items=[("REPLACE", "Replace", "Pick only this"), ("TOGGLE", "Toggle", ""), ("ADD", "Add", ""),
                             ("REMOVE", "Remove", "")], default="REPLACE")

    def invoke(self, context, event):
        mode = context.scene.surfcore_pick_mode
        mouse = (event.mouse_region_x, event.mouse_region_y)
        if mode == "CV":
            if context.mode != 'EDIT_MESH' and context.mode != 'EDIT_CURVE':
                self.report({'INFO'}, NO_CONTROLS)
                return {'CANCELLED'}
            kw = {"REPLACE": dict(deselect_all=True), "TOGGLE": dict(toggle=True), "ADD": dict(extend=True),
                  "REMOVE": dict(deselect=True)}[self.how]
            return bpy.ops.view3d.select('INVOKE_DEFAULT', location=mouse, **kw)
        if mode == "HULL":
            if context.mode != 'EDIT_MESH':
                return {'CANCELLED'}
            found = hull_line_at(context, mouse)
            if self.how == "REPLACE":
                for o in context.objects_in_mode:
                    obm = bmesh.from_edit_mesh(o.data)
                    for v in obm.verts:
                        v.select_set(False)
                    obm.select_flush_mode()
                    bmesh.update_edit_mesh(o.data, loop_triangles=False, destructive=False)
            if not found:
                return {'FINISHED'} if self.how == "REPLACE" else {'CANCELLED'}
            ob, idx = found
            bm = bmesh.from_edit_mesh(ob.data)
            bm.verts.ensure_lookup_table()
            if self.how == "TOGGLE":
                state = not all(bm.verts[k].select for k in idx)
            else:
                state = self.how in ("ADD", "REPLACE")
            for k in idx:
                bm.verts[k].select_set(state)
            bm.select_flush_mode()
            bmesh.update_edit_mesh(ob.data, loop_triangles=False, destructive=False)
            return {'FINISHED'}
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        if mode == "EDGE":
            from .edges import edge_at, picked, set_picked
            e = edge_at(context, mouse)
            cur = picked(context.scene)
            if self.how == "REPLACE":
                cur = [e] if e else []
            elif e is None:
                return {'CANCELLED'}
            elif self.how == "ADD":
                cur = cur if e in cur else cur + [e]
            elif self.how == "REMOVE":
                cur = [x for x in cur if x != e]
            else:
                cur = [x for x in cur if x != e] if e in cur else cur + [e]
            set_picked(context.scene, cur)
            return {'FINISHED'}
        if mode == "CHAIN":
            from .importing import chain_from
            ob = pick_object_at(context, mouse, "SURFACES")
            if ob is None:
                if self.how == "REPLACE":
                    for o in context.selected_objects:
                        o.select_set(False)
                    from . import sync_display_selection
                    sync_display_selection(context.view_layer)
                    return {'FINISHED'}
                return {'CANCELLED'}
            obs, stops = chain_from(context, ob)
            apply_pick(context, obs, self.how)
            self.report({'INFO'}, f"Pick Chain: {len(obs)} surfaces from {ob.name}"
                                  f" (stopped at {stops} edges outside the tolerances)")
            return {'FINISHED'}
        ob = pick_object_at(context, mouse, mode)
        if ob is None:
            if self.how == "REPLACE":
                for o in context.selected_objects:
                    o.select_set(False)
                from . import sync_display_selection
                sync_display_selection(context.view_layer)
                return {'FINISHED'}
            return {'CANCELLED'}
        g = top_group(ob) if mode == "OBJECT" else None
        if g is not None:               # Alias' Pick Object picks the whole top-level group
            how = self.how
            if how == "TOGGLE":
                how = "REMOVE" if g.select_get() else "ADD"
            apply_pick(context, group_members(g), how)
            return {'FINISHED'}
        apply_pick(context, [ob], self.how)
        from .surftools import note_pick_point
        note_pick_point(context, ob, mouse)
        return {'FINISHED'}


SELSET_KEY = "sc_selection_sets"          # scene: {name: [object names]}


def _sets(scene):
    import json as _json
    try:
        return _json.loads(scene.get(SELSET_KEY, "") or "{}")
    except ValueError:
        return {}


def _set_items(self, context):
    names = sorted(_sets(context.scene)) if context else []
    return [(n, n, "") for n in names] or [("", "(none saved)", "")]


class SURFCORE_OT_selection_set(bpy.types.Operator):
    """Selection Set: save the current pick under a name, or pick a saved set again"""
    bl_idname = "surfcore.selection_set"
    bl_label = "Selection Set"
    bl_options = {'REGISTER', 'UNDO'}
    action: EnumProperty(name="Action", items=[("SAVE", "Save the pick", ""), ("PICK", "Pick a saved set", ""),
                                               ("ADD", "Add a saved set to the pick", ""),
                                               ("DELETE", "Delete a saved set", "")], default="SAVE")
    name: bpy.props.StringProperty(name="Name", default="set")
    saved: EnumProperty(name="Saved set", items=_set_items)

    def invoke(self, context, event):
        n = len(_sets(context.scene)) + 1
        self.name = f"set {n}"
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "action")
        if self.action == "SAVE":
            lay.prop(self, "name")
        else:
            lay.prop(self, "saved")

    def execute(self, context):
        import json as _json
        sets = _sets(context.scene)
        if self.action == "SAVE":
            names = [o.name for o in context.selected_objects if not o.get("sc_display")]
            if not names:
                self.report({'INFO'}, "Selection Set: nothing is picked")
                return {'CANCELLED'}
            sets[self.name] = names
            context.scene[SELSET_KEY] = _json.dumps(sets)
            self.report({'INFO'}, f"Selection Set '{self.name}': {len(names)} object(s)")
            return {'FINISHED'}
        if self.saved not in sets:
            self.report({'INFO'}, "Selection Set: no such set")
            return {'CANCELLED'}
        if self.action == "DELETE":
            del sets[self.saved]
            context.scene[SELSET_KEY] = _json.dumps(sets)
            return {'FINISHED'}
        obs = [bpy.data.objects[n] for n in sets[self.saved] if n in bpy.data.objects]
        from .picking import apply_pick
        apply_pick(context, obs, "REPLACE" if self.action == "PICK" else "ADD")
        self.report({'INFO'}, f"Selection Set '{self.saved}': {len(obs)} object(s) picked")
        return {'FINISHED'}


class SURFCORE_OT_pick_visible(bpy.types.Operator):
    """Pick Visible: pick every visible object of the current pick mode (curves, surfaces, locators ...)"""
    bl_idname = "surfcore.pick_visible"
    bl_label = "Pick Visible"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        mode = context.scene.surfcore_pick_mode
        if mode in ("CV", "HULL", "EDGE", "CHAIN"):
            mode = "OBJECT"
        obs = [o for o in context.visible_objects if matches(o, mode) and o.type != 'LIGHT' and o.type != 'CAMERA']
        apply_pick(context, obs, "REPLACE")
        self.report({'INFO'}, f"Pick Visible: {len(obs)} object(s)")
        return {'FINISHED'}


class SURFCORE_OT_pick_nothing(bpy.types.Operator):
    """Pick nothing: clear the selection and return to object picking"""
    bl_idname = "surfcore.pick_nothing"
    bl_label = "Pick Nothing"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        for ob in context.selected_objects:
            ob.select_set(False)
        context.view_layer.objects.active = None
        context.scene.surfcore_pick_mode = "OBJECT"
        return {'FINISHED'}


class SURFCORE_OT_pick_mode(bpy.types.Operator):
    """Switch the pick mode and make the Pick tool active"""
    bl_idname = "surfcore.pick_mode"
    bl_label = "Pick Mode"
    bl_options = {'REGISTER', 'UNDO'}

    mode: EnumProperty(items=PICK_MODES, default="OBJECT")

    def execute(self, context):
        api = _api()
        context.scene.surfcore_pick_mode = self.mode
        if self.mode in {"CV", "HULL"}:
            # As in Alias: only objects whose controls are displayed offer CVs and hulls to pick.
            if context.mode != 'OBJECT':
                bpy.ops.object.mode_set(mode='OBJECT')
            from .curves import is_sc_curve
            surfs = [o for o in context.visible_objects
                     if (api["is_surface"](o) or (is_sc_curve(o) and self.mode == "CV"))
                     and api["controls_on"](o) and not is_templated(o)]
            curves = [o for o in context.selected_objects if o.type == 'CURVE' and self.mode == "CV"]
            meshes = surfs or curves
            for o in context.view_layer.objects:      # displayed surfaces too: only cages enter edit mode
                if o.select_get():
                    o.select_set(False)
            for o in meshes:
                o.select_set(True)
            from . import remember_selection
            remember_selection(context.view_layer)     # cages only: their displays stay out of Edit Mode
            if not meshes:
                self.report({'INFO'}, NO_CONTROLS)
            if meshes:
                context.view_layer.objects.active = meshes[0]
                bpy.ops.object.mode_set(mode='EDIT')
                if meshes[0].type == 'MESH':
                    bpy.ops.mesh.select_mode(type='VERT')
                    bpy.ops.mesh.select_all(action='DESELECT')
        elif context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        try:
            bpy.ops.wm.tool_set_by_id(name="surfcore.pick_tool")
        except (RuntimeError, TypeError):
            pass
        return {'FINISHED'}


# --------------------------------------------------------------------------- display commands

NO_CONTROLS = ("No CVs are displayed. Pick the surface, then Controls ON "
               "(Alt+Shift+C, or the Display marking menu), then pick CVs or hulls")


def _with_display(obs):
    api = _api()
    out = []
    for o in obs:
        out.append(o)
        out += [c for c in o.children if c.get(api["DISPLAY_KEY"])]
    return out


class SURFCORE_OT_toggle_template(bpy.types.Operator):
    """Toggle template: templated objects are shown as wireframe and are not picked by normal picks"""
    bl_idname = "surfcore.toggle_template"
    bl_label = "Toggle Template"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        obs = list(context.selected_objects)
        for ob in obs:
            on = not is_templated(ob)
            ob[TEMPLATE_KEY] = on
            for o in _with_display([ob]):
                o.display_type = 'WIRE' if on else ('WIRE' if o is ob and o.type == 'MESH' and "sc_surface" in o else 'TEXTURED')
            ob.select_set(False)
        return {'FINISHED'}


class SURFCORE_OT_toggle_shade(bpy.types.Operator):
    """Toggle shaded display of the selected surfaces (or of all surfaces when nothing is selected)"""
    bl_idname = "surfcore.toggle_shade"
    bl_label = "Toggle Shade"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        api = _api()
        obs = [o for o in context.selected_objects if api["is_surface"](o)] or \
              [o for o in context.visible_objects if api["is_surface"](o)]
        disp = [c for o in obs for c in o.children if c.get(api["DISPLAY_KEY"])]
        shade = any(d.display_type == 'WIRE' for d in disp)
        for d in disp:
            d.display_type = 'TEXTURED' if shade else 'WIRE'
        return {'FINISHED'}


class SURFCORE_OT_controls(bpy.types.Operator):
    """Controls ON/OFF: show or hide the CVs and hulls of the picked curves and surfaces (or of all).
    Only objects whose controls are shown offer CVs and hulls to Pick CV / Pick Hull"""
    bl_idname = "surfcore.controls"
    bl_label = "Controls"
    bl_options = {'REGISTER', 'UNDO'}

    show: BoolProperty(name="Show", default=True)
    scope: EnumProperty(name="Scope", items=[("ACTIVE", "Active", "The picked objects"), ("ALL", "All", "Every curve and surface")],
                        default="ACTIVE")

    def execute(self, context):
        from .curves import is_sc_curve
        api = _api()
        pick_mode = context.scene.surfcore_pick_mode
        has_controls = lambda o: api["is_surface"](o) or is_sc_curve(o)      # surfaces and curves
        if self.scope == "ALL":
            obs = [o for o in context.scene.objects if has_controls(o)]
        else:
            obs = list(context.objects_in_mode) if context.mode == 'EDIT_MESH' else list(context.selected_objects)
            obs = [owner(o) for o in obs]
            obs = [o for i, o in enumerate(obs) if has_controls(o) and o not in obs[:i]]
            if not obs:
                self.report({'INFO'}, "Pick the curves or surfaces first")
                return {'CANCELLED'}
        was_edit = context.mode != 'OBJECT'
        if was_edit:
            bpy.ops.object.mode_set(mode='OBJECT')
        for o in obs:
            api["set_controls"](o, self.show)
        if pick_mode in {"CV", "HULL"}:
            bpy.ops.surfcore.pick_mode(mode=pick_mode)       # re-enter with the new set of shown controls
        return {'FINISHED'}


CONTROL_KEYS = (  # Alias default shortcuts
    ("C", True, True, "ACTIVE"),    # Alt+Shift+C  active (picked) controls on
    ("O", False, True, "ACTIVE"),   # Alt+Shift+O  active controls off
    ("C", True, False, "ALL"),      # Alt+C        all controls on
    ("O", False, False, "ALL"),     # Alt+O        all controls off
)
_keymaps = []


class SURFCORE_OT_visibility(bpy.types.Operator):
    """Hide picked, hide unpicked, show all, or swap visible and hidden (surfaces keep their display)"""
    bl_idname = "surfcore.visibility"
    bl_label = "Visibility"
    bl_options = {'REGISTER', 'UNDO'}

    action: EnumProperty(items=[("HIDE", "Invisible", ""), ("HIDE_UNSELECTED", "Hide Unselected", ""),
                                ("SHOW_ALL", "Visible", ""), ("SWAP", "Toggle Visibility", "")], default="HIDE")

    def execute(self, context):
        api = _api()
        layer = context.view_layer
        roots = [o for o in context.scene.objects if not o.get(api["DISPLAY_KEY"])]
        sel = set(o.name for o in context.selected_objects)
        for o in roots:
            hidden = o.hide_get(view_layer=layer)
            if self.action == "HIDE":
                new = True if o.name in sel else hidden
            elif self.action == "HIDE_UNSELECTED":
                new = hidden or o.name not in sel
            elif self.action == "SHOW_ALL":
                new = False
            else:
                new = not hidden
            for x in _with_display([o]):
                x.hide_set(new, view_layer=layer)
        return {'FINISHED'}


class SURFCORE_OT_center_pivot(bpy.types.Operator):
    """Move the pivot (origin) to the centre of the object, keeping surfaces in double precision"""
    bl_idname = "surfcore.center_pivot"
    bl_label = "Center Pivot"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        api = _api()
        for ob in context.selected_objects:
            if api["is_surface"](ob):
                pts = api["cage_points"](ob)
                lo = [min(p[k] for p in pts) for k in range(3)]
                hi = [max(p[k] for p in pts) for k in range(3)]
                c = [(lo[k] + hi[k]) / 2 for k in range(3)]
                world_shift = ob.matrix_world.to_3x3() @ Vector(c)
                api["set_cage_points"](ob, [(p[0] - c[0], p[1] - c[1], p[2] - c[2]) for p in pts])
                ob.location = ob.location + world_shift
            else:
                for o in context.selected_objects:
                    o.select_set(o == ob)
                context.view_layer.objects.active = ob
                bpy.ops.object.origin_set(type='ORIGIN_GEOMETRY', center='BOUNDS')
        return {'FINISHED'}


class SURFCORE_OT_query_edit(bpy.types.Operator):
    """Query and edit: show a surface's degree, spans and control points; edit one picked control point exactly"""
    bl_idname = "surfcore.query_edit"
    bl_label = "Query Edit"
    bl_options = {'REGISTER', 'UNDO'}

    position: FloatVectorProperty(name="Position", size=3, precision=6, subtype='XYZ')

    def _target(self, context):
        api = _api()
        ob = context.active_object
        if not api["is_surface"](ob):
            return None, None
        idx = None
        if ob.mode == 'EDIT':
            bm = bmesh.from_edit_mesh(ob.data)
            sel = [v.index for v in bm.verts if v.select]
            idx = sel[0] if len(sel) == 1 else None
        return ob, idx

    def invoke(self, context, event):
        ob, idx = self._target(context)
        if ob is None:
            self.report({'WARNING'}, "Pick a surface (or one of its control points) first")
            return {'CANCELLED'}
        if idx is not None:
            self.position = _api()["cage_points"](ob)[idx]
        return context.window_manager.invoke_props_dialog(self, width=360)

    def draw(self, context):
        api = _api()
        ob, idx = self._target(context)
        d = api["surf_def"](ob)
        col = self.layout.column()
        col.label(text=f"{ob.name}: degree {d['du']} x {d['dv']}, control points {d['nu']} x {d['nv']}")
        spans_u = len(set(d['ku'])) - 1
        spans_v = len(set(d['kv'])) - 1
        col.label(text=f"spans {spans_u} x {spans_v}, rational: no")
        if idx is not None:
            col.label(text=f"control point {idx // d['nv']}, {idx % d['nv']} (local, double precision)")
            col.prop(self, "position", text="")
        else:
            col.label(text="Pick exactly one control point to edit its position")

    def execute(self, context):
        api = _api()
        ob, idx = self._target(context)
        if ob is None or idx is None:
            return {'FINISHED'}
        bpy.ops.object.mode_set(mode='OBJECT')
        pts = api["cage_points"](ob)
        pts[idx] = tuple(self.position)
        api["set_cage_points"](ob, pts)
        bpy.ops.object.mode_set(mode='EDIT')
        return {'FINISHED'}


class SURFCORE_OT_transform_cv(bpy.types.Operator):
    """Move the picked control points (enters CV picking when needed)"""
    bl_idname = "surfcore.transform_cv"
    bl_label = "Transform CV"
    bl_options = {'REGISTER', 'UNDO'}

    def invoke(self, context, event):
        if context.mode not in {'EDIT_MESH', 'EDIT_CURVE'}:
            bpy.ops.surfcore.pick_mode(mode="CV")
            self.report({'INFO'}, "Pick control points, then use Transform CV again")
            return {'FINISHED'}
        bpy.ops.wm.tool_set_by_id(name="surfcore.move_tool")
        return {'FINISHED'}


class SURFCORE_OT_move_pivot(bpy.types.Operator):
    """Toggle moving the pivot only (the object stays where it is)"""
    bl_idname = "surfcore.move_pivot"
    bl_label = "Move Pivot"

    def execute(self, context):
        ts = context.scene.tool_settings
        ts.use_transform_data_origin = not ts.use_transform_data_origin
        self.report({'INFO'}, "Move pivot: " + ("on (move now moves the pivot)" if ts.use_transform_data_origin else "off"))
        return {'FINISHED'}


# --------------------------------------------------------------------------- the Pick tool

class SURFCORE_TL_pick(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "surfcore.pick_tool"
    bl_label = "Pick (click = only this, Ctrl+click = add)"
    bl_description = "Click picks only this item; Ctrl+click adds; middle click adds, right click removes; drag for a box (Ctrl or middle drag adds)"
    bl_icon = "ops.generic.select"
    bl_widget = None
    bl_keymap = (
        ("surfcore.pick_click", {"type": 'LEFTMOUSE', "value": 'CLICK'}, {"properties": [("how", 'REPLACE')]}),
        ("surfcore.pick_click", {"type": 'LEFTMOUSE', "value": 'CLICK', "ctrl": True}, {"properties": [("how", 'ADD')]}),
        ("view3d.select_box", {"type": 'LEFTMOUSE', "value": 'CLICK_DRAG'}, {"properties": [("mode", 'SET')]}),
        ("view3d.select_box", {"type": 'LEFTMOUSE', "value": 'CLICK_DRAG', "ctrl": True}, {"properties": [("mode", 'ADD')]}),
        ("surfcore.mouse", {"type": 'MIDDLEMOUSE', "value": 'PRESS'},
         {"properties": [("kind", 'PICK'), ("button", 'MIDDLEMOUSE'), ("how", 'ADD')]}),
        ("surfcore.mouse", {"type": 'RIGHTMOUSE', "value": 'PRESS'},
         {"properties": [("kind", 'PICK'), ("button", 'RIGHTMOUSE'), ("how", 'REMOVE')]}),
    )

    def draw_settings(context, layout, tool):
        layout.prop(context.scene, "surfcore_pick_mode", text="Pick")
        if context.scene.surfcore_pick_mode == "CHAIN":
            s = context.scene.surfcore_chain
            layout.prop(s, "tangent")
            layout.prop(s, "use_construction")
            if not s.use_construction:
                layout.prop(s, "gap")
                layout.prop(s, "angle")


class SURFCORE_TL_pick_edit(SURFCORE_TL_pick):
    bl_context_mode = 'EDIT_MESH'



# --------------------------------------------------------------------------- Move / Rotate / Scale tools
# Blender's own keymaps react to the *press* of the middle button (orbit the view) and the right
# button (context menu) before a tool ever sees a drag. So every Surfcore tool binds the press of
# all three buttons to one modal operator, SURFCORE_OT_mouse, which owns the whole gesture:
#   released without moving  -> pick (click = only this, Ctrl+click = add, middle = add, right = remove)
#   dragged                  -> the tool's transform, done by Surfcore itself (no Blender transform modal)
# Directions, exactly as in Alias:
#   Move, Non-proportional Scale   perspective view: left = X, middle = Y, right = Z (world)
#                                  orthographic view: left = free in the view plane,
#                                  middle = horizontal, right = vertical
#   Rotate                         left = X, middle = Y, right = Z in every view
#   Scale                          uniform, any button
# Camera stays on Shift+Alt + left/middle/right (set up in mmenus.py).

BUTTONS = ('LEFTMOUSE', 'MIDDLEMOUSE', 'RIGHTMOUSE')
BUTTON_AXIS = {'LEFTMOUSE': 0, 'MIDDLEMOUSE': 1, 'RIGHTMOUSE': 2}
CLICK_HOW = {'LEFTMOUSE': 'REPLACE', 'MIDDLEMOUSE': 'ADD', 'RIGHTMOUSE': 'REMOVE'}


def _mouse_keymap(kind):
    items = []
    for btn in BUTTONS:
        items.append(("surfcore.mouse", {"type": btn, "value": 'PRESS'},
                      {"properties": [("kind", kind), ("button", btn), ("how", CLICK_HOW[btn])]}))
    items.append(("surfcore.mouse", {"type": 'LEFTMOUSE', "value": 'PRESS', "ctrl": True},
                  {"properties": [("kind", kind), ("button", 'LEFTMOUSE'), ("how", 'ADD')]}))
    return tuple(items)


def _np(v):
    return np.array(v, dtype=np.float64)


class SURFCORE_OT_mouse(bpy.types.Operator):
    """Click to pick, drag to transform (the button chooses the direction)"""
    bl_idname = "surfcore.mouse"
    bl_label = "Surfcore Mouse"
    bl_options = {'REGISTER', 'UNDO', 'BLOCKING'}

    kind: EnumProperty(items=[("PICK", "Pick", ""), ("MOVE", "Move", ""), ("ROTATE", "Rotate", ""),
                              ("SCALE_NP", "Non-proportional Scale", ""), ("SCALE", "Scale", "")], default="MOVE")
    button: EnumProperty(items=[(b, b, "") for b in BUTTONS], default='LEFTMOUSE')
    how: EnumProperty(items=[("REPLACE", "Replace", ""), ("TOGGLE", "Toggle", ""), ("ADD", "Add", ""),
                             ("REMOVE", "Remove", "")], default="REPLACE")

    # ---------------------------------------------------------------- gesture
    def invoke(self, context, event):
        if context.area is None or context.area.type != 'VIEW_3D' or context.region_data is None:
            return {'PASS_THROUGH'}
        self.start = (event.mouse_region_x, event.mouse_region_y)
        self.dragging = False
        self.targets = None
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        if event.type == 'MOUSEMOVE':
            pos = (event.mouse_region_x, event.mouse_region_y)
            self.mods = (event.alt, event.ctrl)
            if not self.dragging:
                thr = context.preferences.inputs.drag_threshold_mouse
                if abs(pos[0] - self.start[0]) + abs(pos[1] - self.start[1]) < thr:
                    return {'RUNNING_MODAL'}
                self.dragging = True
                if self.kind == "PICK":
                    if self.button == 'MIDDLEMOUSE':
                        # middle drag in the Pick tool: box that adds (Blender's box gesture ends on middle release)
                        bpy.ops.view3d.select_box('INVOKE_DEFAULT', mode='ADD', wait_for_input=False)
                        return {'FINISHED'}
                    self.dragging = False      # right button: no box, the release still removes
                    return {'RUNNING_MODAL'}
                if not self._begin(context):
                    return {'CANCELLED'}
            self._apply(context, pos)
            return {'RUNNING_MODAL'}
        if event.type == self.button and event.value == 'RELEASE':
            if not self.dragging:
                bpy.ops.surfcore.pick_click('INVOKE_DEFAULT', how=self.how)
                return {'FINISHED'}
            self._end(context)
            return {'FINISHED'}
        if event.type == 'ESC' and event.value == 'PRESS':
            if self.dragging:
                self._restore()
                self._end(context)
            return {'CANCELLED'}
        return {'RUNNING_MODAL'}

    # ---------------------------------------------------------------- transform
    def _begin(self, context):
        rv3d = context.region_data
        self.ortho = not rv3d.is_perspective
        vm = rv3d.view_matrix.to_3x3().transposed()      # columns: view right, up, toward viewer
        self.view_x, self.view_y = _np(vm.col[0]), _np(vm.col[1])
        if context.mode == 'EDIT_MESH':
            self.edit = True
            self.targets = []
            for ob in context.objects_in_mode:
                bm = bmesh.from_edit_mesh(ob.data)
                vs = [v for v in bm.verts if v.select]
                if not vs:
                    continue
                M = _np(ob.matrix_world)
                loc = np.array([tuple(v.co) for v in vs], dtype=np.float64)
                world = loc @ M[:3, :3].T + M[:3, 3]
                self.targets.append((ob, bm, vs, world, M))
            if not self.targets:
                self.report({'INFO'}, "Nothing picked")
                return False
            allp = np.vstack([t[3] for t in self.targets])
            self.pivot = allp.mean(axis=0)
        else:
            self.edit = False
            obs = [o for o in context.selected_objects if o.type in {'MESH', 'CURVE', 'EMPTY', 'SURFACE'}
                   and not o.get("sc_display")]
            sel = set(obs)
            obs = [o for o in obs if not any(p in sel for p in o.parent_recursive)]
            if not obs:
                self.report({'INFO'}, "Nothing picked")
                return False
            self.targets = [(o, o.matrix_world.copy()) for o in obs]
            self.pivot = np.mean([_np(o.matrix_world.translation) for o in obs], axis=0)
        self.region, self.rv3d = context.region, rv3d
        self.pix = self._world_per_pixel(self.pivot)
        return True

    def _world_per_pixel(self, p):
        a = view3d_utils.region_2d_to_location_3d(self.region, self.rv3d, (0, 0), Vector(p))
        b = view3d_utils.region_2d_to_location_3d(self.region, self.rv3d, (1, 0), Vector(p))
        return (b - a).length or 1e-3

    def _screen_dir(self, axis_vec):
        """Screen direction (pixels per world unit) of a world direction at the pivot."""
        p = Vector(self.pivot)
        a = view3d_utils.location_3d_to_region_2d(self.region, self.rv3d, p)
        b = view3d_utils.location_3d_to_region_2d(self.region, self.rv3d, p + Vector(axis_vec))
        if a is None or b is None:
            return None
        return np.array([b.x - a.x, b.y - a.y])

    def _drag_along(self, axis_vec, d):
        """World distance along axis_vec that follows the mouse drag d (pixels)."""
        s = self._screen_dir(axis_vec)
        if s is None or s @ s < 1.0:          # axis points at the viewer: use vertical mouse motion
            return d[1] * self.pix
        return float(d @ s) / float(s @ s)

    def _apply(self, context, pos):
        d = np.array([pos[0] - self.start[0], pos[1] - self.start[1]], dtype=np.float64)
        k = BUTTON_AXIS[self.button]
        A = np.eye(4)
        p = self.pivot
        info = ""
        if self.kind == "MOVE":
            if self.ortho:
                if self.button == 'LEFTMOUSE':
                    t = (d[0] * self.view_x + d[1] * self.view_y) * self.pix
                elif self.button == 'MIDDLEMOUSE':
                    t = d[0] * self.pix * self.view_x
                else:
                    t = d[1] * self.pix * self.view_y
            else:
                e = np.eye(3)[k]
                t = self._drag_along(e, d) * e
            alt, ctrl = getattr(self, "mods", (False, False))
            if alt or ctrl:         # Alias snapping while moving: Alt grid, Ctrl point, Ctrl+Alt curve
                from .curves import snap
                names = {o.name for o in context.selected_objects}
                q, what = snap(context, self.region, self.rv3d, pos, alt, ctrl, exclude=names,
                               spacing=context.scene.surfcore_curve.grid_spacing)
                if what:
                    t = np.array(q, dtype=np.float64) - p
                    info = f"[{what} snap] "
            A[:3, 3] = t
            info += "Move  dx %.4f  dy %.4f  dz %.4f" % tuple(t)
        elif self.kind == "ROTATE":
            ang = d[0] * 0.01
            c, s_ = np.cos(ang), np.sin(ang)
            i, j = [(1, 2), (2, 0), (0, 1)][k]
            R = np.eye(3)
            R[i, i], R[i, j], R[j, i], R[j, j] = c, -s_, s_, c
            A[:3, :3] = R
            A[:3, 3] = p - R @ p
            info = "Rotate %s  %.3f deg" % ("XYZ"[k], np.degrees(ang))
        else:
            f = lambda v: max(1e-6, 1.0 + v * 0.005)
            if self.kind == "SCALE":
                S = np.eye(3) * f(d[0])
            elif self.ortho:
                hx = np.outer(self.view_x, self.view_x)
                hy = np.outer(self.view_y, self.view_y)
                fx = f(d[0]) if self.button in ('LEFTMOUSE', 'MIDDLEMOUSE') else 1.0
                fy = f(d[1]) if self.button in ('LEFTMOUSE', 'RIGHTMOUSE') else 1.0
                S = np.eye(3) + (fx - 1.0) * hx + (fy - 1.0) * hy
            else:
                S = np.eye(3)
                S[k, k] = f(d[0])
            A[:3, :3] = S
            A[:3, 3] = p - S @ p
            info = "Scale  %.4f %.4f %.4f" % tuple(np.diag(S)) if self.kind == "SCALE_NP" or self.kind == "SCALE" else ""
        self._set(A)
        context.area.header_text_set(info)

    def _set(self, A):
        from mathutils import Matrix
        if self.edit:
            for ob, bm, vs, world, M in self.targets:
                w = world @ A[:3, :3].T + A[:3, 3]
                Mi = np.linalg.inv(M)
                loc = w @ Mi[:3, :3].T + Mi[:3, 3]
                for v, c in zip(vs, loc):
                    v.co = c
                bmesh.update_edit_mesh(ob.data, loop_triangles=True, destructive=False)
        else:
            for ob, M0 in self.targets:
                if self.kind in ("SCALE_NP", "SCALE"):
                    # scale about the object's own origin, like Alias does for whole objects
                    o = _np(M0.translation)
                    B = A.copy()
                    B[:3, 3] = o - A[:3, :3] @ o
                    ob.matrix_world = Matrix(B.tolist()) @ M0
                else:
                    ob.matrix_world = Matrix(A.tolist()) @ M0

    def _restore(self):
        self._set(np.eye(4))

    def _end(self, context):
        context.area.header_text_set(None)


class SURFCORE_TL_move(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "surfcore.move_tool"
    bl_label = "Move (left X, middle Y, right Z)"
    bl_description = ("Perspective: drag left = X, middle = Y, right = Z. Orthographic: left = free in the view plane, "
                      "middle = horizontal, right = vertical. Click picks (Ctrl+click adds)")
    bl_icon = "ops.transform.translate"
    bl_widget = None
    bl_keymap = _mouse_keymap("MOVE")


class SURFCORE_TL_move_edit(SURFCORE_TL_move):
    bl_context_mode = 'EDIT_MESH'


class SURFCORE_TL_rotate(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "surfcore.rotate_tool"
    bl_label = "Rotate (left X, middle Y, right Z)"
    bl_description = "Drag with the left button to rotate about X, middle about Y, right about Z"
    bl_icon = "ops.transform.rotate"
    bl_widget = None
    bl_keymap = _mouse_keymap("ROTATE")


class SURFCORE_TL_rotate_edit(SURFCORE_TL_rotate):
    bl_context_mode = 'EDIT_MESH'


class SURFCORE_TL_scale_np(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "surfcore.scale_np_tool"
    bl_label = "Non-proportional Scale (left X, middle Y, right Z)"
    bl_description = ("Perspective: drag left = X, middle = Y, right = Z. Orthographic: left = free in the view plane, "
                      "middle = horizontal, right = vertical. Click picks (Ctrl+click adds)")
    bl_icon = "ops.transform.resize"
    bl_widget = None
    bl_keymap = _mouse_keymap("SCALE_NP")


class SURFCORE_TL_scale_np_edit(SURFCORE_TL_scale_np):
    bl_context_mode = 'EDIT_MESH'


class SURFCORE_TL_scale(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "surfcore.scale_tool"
    bl_label = "Scale (proportional, any button)"
    bl_description = "Drag with any mouse button to scale proportionally"
    bl_icon = "ops.transform.resize"
    bl_widget = None
    bl_keymap = _mouse_keymap("SCALE")


class SURFCORE_TL_scale_edit(SURFCORE_TL_scale):
    bl_context_mode = 'EDIT_MESH'


AXIS_TOOLS = (SURFCORE_TL_move, SURFCORE_TL_move_edit, SURFCORE_TL_rotate, SURFCORE_TL_rotate_edit,
              SURFCORE_TL_scale_np, SURFCORE_TL_scale_np_edit, SURFCORE_TL_scale, SURFCORE_TL_scale_edit)


class SURFCORE_OT_use_tool(bpy.types.Operator):
    """Make one of the Surfcore tools active"""
    bl_idname = "surfcore.use_tool"
    bl_label = "Use Tool"

    tool: bpy.props.StringProperty(default="surfcore.move_tool")

    def execute(self, context):
        from .curves import finish
        finish(context)                       # choosing a tool again starts a new curve, as in Alias
        try:
            bpy.ops.wm.tool_set_by_id(name=self.tool)
        except (RuntimeError, TypeError) as e:
            self.report({'WARNING'}, str(e))
            return {'CANCELLED'}
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_mouse, SURFCORE_OT_use_tool, SURFCORE_OT_pick_click, SURFCORE_OT_pick_visible, SURFCORE_OT_selection_set, SURFCORE_OT_pick_nothing, SURFCORE_OT_pick_mode, SURFCORE_OT_toggle_template,
           SURFCORE_OT_toggle_shade, SURFCORE_OT_controls, SURFCORE_OT_visibility, SURFCORE_OT_center_pivot,
           SURFCORE_OT_query_edit, SURFCORE_OT_transform_cv, SURFCORE_OT_move_pivot)


def register():
    bpy.types.Scene.surfcore_pick_mode = EnumProperty(name="Pick mode", items=PICK_MODES, default="OBJECT")
    for c in CLASSES:
        bpy.utils.register_class(c)
    kc = bpy.context.window_manager.keyconfigs.addon
    if kc:
        for km_name in ("Object Mode", "Mesh", "Curve"):
            km = kc.keymaps.new(name=km_name, space_type='EMPTY')
            for key, show, shift, scope in CONTROL_KEYS:
                kmi = km.keymap_items.new("surfcore.controls", key, 'PRESS', alt=True, shift=shift)
                kmi.properties.show = show
                kmi.properties.scope = scope
                _keymaps.append((km, kmi))
    bpy.utils.register_tool(SURFCORE_TL_pick, separator=True, group=False)
    bpy.utils.register_tool(SURFCORE_TL_pick_edit, separator=True, group=False)
    for t in AXIS_TOOLS:
        bpy.utils.register_tool(t, separator=False, group=False)


def unregister():
    for km, kmi in _keymaps:
        try:
            km.keymap_items.remove(kmi)
        except (ReferenceError, RuntimeError):
            pass
    _keymaps.clear()
    for t in reversed(AXIS_TOOLS):
        bpy.utils.unregister_tool(t)
    bpy.utils.unregister_tool(SURFCORE_TL_pick_edit)
    bpy.utils.unregister_tool(SURFCORE_TL_pick)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
    if hasattr(bpy.types.Scene, "surfcore_pick_mode"):
        del bpy.types.Scene.surfcore_pick_mode
