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
    bpy.types.Scene.surfcore_history_suspended = bpy.props.BoolProperty(
        name="Rebuilds Suspended", default=False, options=set(),
        description="Construction history rebuilds are suspended (Suspend / Resume Rebuilds)")


def unregister():
    if hasattr(bpy.types.Scene, "surfcore_history_suspended"):
        del bpy.types.Scene.surfcore_history_suspended
    bpy.utils.unregister_class(SURFCORE_OT_history_rebuilds)
