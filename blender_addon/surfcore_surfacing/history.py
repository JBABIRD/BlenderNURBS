# SPDX-License-Identifier: GPL-3.0-or-later
"""Construction History Functions after Alias 2027: Suspend Rebuilds, Resume Rebuilds, Toggle Rebuilds.

While rebuilds are suspended, objects with construction history do not follow their inputs: every changed input is
remembered (scene key `sc_history_pending`, kept in the .blend), and Resume Rebuilds brings the outputs up to date in
one go. Everything else (displays, curve shapes, picking) goes on as usual.
"""
import json

import bpy

PENDING_KEY = "sc_history_pending"


def suspended(scene=None):
    scene = scene or bpy.context.scene
    return bool(getattr(scene, "surfcore_history_suspended", False))


def defer(name, scene=None):
    """Remember a changed input while rebuilds are suspended. True: deferred (the caller does nothing now)."""
    scene = scene or bpy.context.scene
    if not suspended(scene):
        return False
    try:
        names = json.loads(scene.get(PENDING_KEY, "[]"))
    except ValueError:
        names = []
    if name not in names:
        names.append(name)
        scene[PENDING_KEY] = json.dumps(names)
    return True


def pending(scene=None):
    scene = scene or bpy.context.scene
    try:
        return json.loads(scene.get(PENDING_KEY, "[]"))
    except ValueError:
        return []


def resume(scene=None):
    """Rebuilds on again; the outputs of every input changed meanwhile are rebuilt. Returns how many inputs."""
    import sys
    from .surftools import update_builds_using
    pkg = sys.modules[__package__]
    scene = scene or bpy.context.scene
    scene.surfcore_history_suspended = False
    names = pending(scene)
    if PENDING_KEY in scene:
        del scene[PENDING_KEY]
    for n in names:
        if bpy.data.objects.get(n) is not None:
            update_builds_using(n, force=True)
    pkg.update_blends_from([n for n in names if bpy.data.objects.get(n) is not None])
    return len(names)


class SURFCORE_OT_history_rebuilds(bpy.types.Operator):
    """Suspend / Resume / Toggle Rebuilds (Alias: Construction History Functions): while suspended, objects with
    history do not follow their inputs; Resume rebuilds them from the inputs changed meanwhile"""
    bl_idname = "surfcore.history_rebuilds"
    bl_label = "Rebuilds"
    bl_options = {'REGISTER', 'UNDO'}
    action: bpy.props.EnumProperty(name="Action", items=[("SUSPEND", "Suspend Rebuilds", ""),
                                                         ("RESUME", "Resume Rebuilds", ""),
                                                         ("TOGGLE", "Toggle Rebuilds", "")], default="TOGGLE")

    @classmethod
    def description(cls, context, props):
        return {"SUSPEND": "Suspend Rebuilds (Alias): objects with construction history stop following their inputs",
                "RESUME": "Resume Rebuilds (Alias): objects with construction history follow their inputs again, "
                          "and are rebuilt from the changes made meanwhile",
                "TOGGLE": "Toggle Rebuilds (Alias): suspend or resume the construction history rebuilds"}[props.action]

    def execute(self, context):
        scene = context.scene
        act = self.action
        if act == "TOGGLE":
            act = "RESUME" if suspended(scene) else "SUSPEND"
        if act == "SUSPEND":
            scene.surfcore_history_suspended = True
            self.report({'INFO'}, "Rebuilds suspended: objects with history keep their shape until Resume Rebuilds")
        else:
            n = resume(scene)
            self.report({'INFO'}, f"Rebuilds resumed: {n} changed input(s) brought up to date")
        return {'FINISHED'}


# --------------------------------------------------------------------------- Query Edit: edit construction history
# Alias 2027.1 (Object Edit > Query Edit, left click on an object with history): the tool that built the object
# opens again with its stored options (Variable Surface Offset: its Control window and corner manipulators), and a
# change rebuilds the object. Surfcore: the variable Surface Fillet and Variable Surface Offset get their
# manipulators; every other history object gets a window with the options kept in its history (sc_build).

LENGTH_KEYS = ("radius", "length", "distance", "tolerance", "tol", "width", "gap", "pitch", "min_radius",
               "end_radius", "center_radius")
ANGLE_KEYS = ("angle", "sweep", "wall_angle", "draft_angle", "parting_angle")
INT_KEYS = ("degree", "spans", "max_spans", "min_degree", "along_degree", "degree_along", "degree_across",
            "spans_along", "max_new_spans")
BOOL_KEYS = ("flip", "edge_accuracy", "theoretical", "create_trim", "single", "periodic")
FLOAT_KEYS = ("end_scale", "influence_13", "influence_24", "range_start", "range_end")


def editable_options(spec):
    """(key, kind, value) of the options in a history spec that the history window edits."""
    out = []
    for k, v in spec.items():
        if isinstance(v, bool):
            if k in BOOL_KEYS:
                out.append((k, "BOOL", v))
        elif isinstance(v, int) and k in INT_KEYS:
            out.append((k, "INT", v))
        elif isinstance(v, (int, float)):
            if k in LENGTH_KEYS:
                out.append((k, "LENGTH", float(v)))
            elif k in ANGLE_KEYS:
                out.append((k, "ANGLE", float(v)))
            elif k in FLOAT_KEYS:
                out.append((k, "FLOAT", float(v)))
    return out


def history_spec(ob):
    """The surface history spec of `ob` (dict), or None (no history, a curve's or an array copy's)."""
    from .surftools import BUILD_KEY
    if ob is None or BUILD_KEY not in ob or "sc_surface" not in ob:
        return None
    try:
        spec = json.loads(ob[BUILD_KEY])
    except ValueError:
        return None
    if not isinstance(spec, dict) or spec.get("tool") in (None, "ARRAYCOPY"):
        return None
    return spec


class SurfcoreHistoryOption(bpy.types.PropertyGroup):
    key: bpy.props.StringProperty()
    kind: bpy.props.StringProperty()
    length: bpy.props.FloatProperty(name="Value", unit='LENGTH', precision=4)
    angle: bpy.props.FloatProperty(name="Value", precision=4)          # degrees, as the tools store them
    number: bpy.props.FloatProperty(name="Value", precision=4)
    whole: bpy.props.IntProperty(name="Value", min=0)
    flag: bpy.props.BoolProperty(name="Value")


def fill_options(context, ob, spec):
    wm = context.window_manager
    wm.surfcore_history_target = ob.name
    items = wm.surfcore_history_options
    items.clear()
    for k, kind, v in editable_options(spec):
        it = items.add()
        it.key, it.kind = k, kind
        if kind == "LENGTH":
            it.length = v
        elif kind == "ANGLE":
            it.angle = v
        elif kind == "FLOAT":
            it.number = v
        elif kind == "INT":
            it.whole = v
        else:
            it.flag = v
    return len(items)


def apply_options(context, ob):
    """Write the history window's values into `ob`'s history and rebuild it (and what is built from it)."""
    from .surftools import BUILD_KEY, make_or_update, update_builds_using
    spec = history_spec(ob)
    if spec is None:
        raise ValueError(f"{ob.name} has no construction history")
    old = ob[BUILD_KEY]
    for it in context.window_manager.surfcore_history_options:
        if it.key in spec:
            spec[it.key] = {"LENGTH": it.length, "ANGLE": it.angle, "FLOAT": it.number, "INT": it.whole,
                            "BOOL": it.flag}[it.kind]
    try:
        make_or_update(ob, spec, ob.name, ob.users_collection)
    except Exception:
        ob[BUILD_KEY] = old
        raise
    update_builds_using(ob.name)
    return spec


def _title(key):
    return key.replace("_", " ").capitalize()


class SURFCORE_OT_history_edit(bpy.types.Operator):
    """Edit construction history (Alias: Query Edit, left click): change the options an object was built with;
    it is rebuilt from its inputs"""
    bl_idname = "surfcore.history_edit"
    bl_label = "Edit Construction History"
    bl_options = {'REGISTER', 'UNDO'}
    target: bpy.props.StringProperty(name="Object", default="", options={'HIDDEN', 'SKIP_SAVE'})

    def _object(self, context):
        return bpy.data.objects.get(self.target) if self.target else context.active_object

    def invoke(self, context, event):
        ob = self._object(context)
        spec = history_spec(ob)
        if spec is None:
            self.report({'WARNING'}, "Pick an object with construction history")
            return {'CANCELLED'}
        self.target = ob.name
        tool = spec.get("tool")
        if tool == "VAROFFSET":                       # Alias: the Control window and the corner manipulators
            from .varoffman import start_later
            start_later(ob.name)
            return {'FINISHED'}
        from .filletradius import is_variable_fillet, start_later as fillet_start
        if is_variable_fillet(ob):
            fillet_start(ob.name)
            return {'FINISHED'}
        from .profileman import is_profile, start_later as profile_start
        if is_profile(ob):
            profile_start(ob.name)
            return {'FINISHED'}
        from .meshman import has_manips, start_later as mesh_start
        if has_manips(ob):                            # Surface From Mesh, Combine Surfaces
            mesh_start(ob.name)
            return {'FINISHED'}
        if not fill_options(context, ob, spec):
            self.report({'INFO'}, f"{ob.name}: {tool} history has no options to change; it follows its inputs")
            return {'CANCELLED'}
        return context.window_manager.invoke_props_dialog(self, width=340, title=f"{ob.name}: {tool} history")

    def draw(self, context):
        col = self.layout.column()
        for it in context.window_manager.surfcore_history_options:
            row = col.row()
            row.label(text=_title(it.key))
            row.prop(it, {"LENGTH": "length", "ANGLE": "angle", "FLOAT": "number", "INT": "whole",
                          "BOOL": "flag"}[it.kind], text="")

    def execute(self, context):
        ob = self._object(context)
        if ob is None or context.window_manager.surfcore_history_target != ob.name:
            self.report({'WARNING'}, "No construction history window open for this object")
            return {'CANCELLED'}
        try:
            spec = apply_options(context, ob)
        except Exception as e:
            self.report({'ERROR'}, f"History: {e}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"{ob.name} rebuilt ({spec.get('tool')})")
        return {'FINISHED'}


def draw_box(layout, context):
    sc_ = context.scene
    col = layout.column(align=True)
    on = suspended(sc_)
    col.label(text="Construction History: " + (f"suspended ({len(pending(sc_))} changed)" if on else "rebuilds on"))
    row = col.row(align=True)
    row.operator("surfcore.history_rebuilds", text="Suspend Rebuilds", depress=on).action = "SUSPEND"
    row.operator("surfcore.history_rebuilds", text="Resume Rebuilds").action = "RESUME"


def register():
    bpy.utils.register_class(SURFCORE_OT_history_rebuilds)
    bpy.utils.register_class(SurfcoreHistoryOption)
    bpy.utils.register_class(SURFCORE_OT_history_edit)
    bpy.types.WindowManager.surfcore_history_options = bpy.props.CollectionProperty(type=SurfcoreHistoryOption)
    bpy.types.WindowManager.surfcore_history_target = bpy.props.StringProperty(default="")
    bpy.types.Scene.surfcore_history_suspended = bpy.props.BoolProperty(
        name="Rebuilds Suspended", default=False, options=set(),
        description="Construction history rebuilds are suspended (Suspend / Resume Rebuilds)")


def unregister():
    if hasattr(bpy.types.Scene, "surfcore_history_suspended"):
        del bpy.types.Scene.surfcore_history_suspended
    for k in ("surfcore_history_options", "surfcore_history_target"):
        if hasattr(bpy.types.WindowManager, k):
            delattr(bpy.types.WindowManager, k)
    bpy.utils.unregister_class(SURFCORE_OT_history_edit)
    bpy.utils.unregister_class(SurfcoreHistoryOption)
    bpy.utils.unregister_class(SURFCORE_OT_history_rebuilds)
