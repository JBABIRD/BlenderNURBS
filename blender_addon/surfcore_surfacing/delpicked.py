# SPDX-License-Identifier: GPL-3.0-or-later
"""Delete for many picked objects in one go (Object Mode: X, Del, Surfcore's Delete menu and marking menus). Blender's Delete asks for every picked
object whether linked data uses it, and looks through the whole file each time: 2650 surfaces took 12 s, 5050 took 40 s. A local object is never
used by linked data, so these are taken out together here (the same deleting inside Blender); the last one goes through Blender's own Delete, which
sees to the views. What Blender may refuse (linked objects, library overrides) and small picks are left to Blender altogether."""
import bpy
from bpy.props import BoolProperty

MANY = 20               # from so many picked objects on (cages and displays; below it Blender is as fast)
KEYS = ("X", "DEL", "BACK_SPACE")
_keymaps = []


def together(obs, everywhere=False):
    """Those of the picked objects `obs` that can go in one step, all but one of them; none when the pick is Blender's to judge. An object used
    more than once (in several scenes) is only taken out of this scene by Blender, except with Delete Global (everywhere)."""
    if len(obs) < MANY or any(o.library is not None or o.override_library is not None for o in obs):
        return []
    return [o for o in obs if everywhere or o.users - o.use_fake_user <= 1][:-1]


def _blenders_key(context, event):
    """Blender's Delete on this key, as the user has it in the preferences, or None."""
    km = context.window_manager.keyconfigs.user.keymaps.get("Object Mode")
    for i in km.keymap_items if km is not None else ():
        if i.idname == "object.delete" and i.active and i.type == event.type and i.value == 'PRESS' and (i.any or (
                bool(i.shift), bool(i.ctrl), bool(i.alt), bool(i.oskey)) == (event.shift, event.ctrl, event.alt, event.oskey)):
            return i
    return None


class SURFCORE_OT_delete_picked(bpy.types.Operator):
    """Delete the picked objects"""
    bl_idname = "surfcore.delete_picked"
    bl_label = "Delete"
    bl_options = {'REGISTER', 'UNDO'}
    _sc_starts_tool = True                  # (as Blender's Delete: no tool of its own, a running one goes on, Enter does not repeat it)

    use_global: BoolProperty(options={'HIDDEN', 'SKIP_SAVE'})
    confirm: BoolProperty(default=True, options={'HIDDEN', 'SKIP_SAVE'})
    key: BoolProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def invoke(self, context, event):
        if self.key:
            i = _blenders_key(context, event)
            if i is None or not together(context.selected_objects, i.properties.use_global):
                return {'PASS_THROUGH'}
            self.use_global, self.confirm = i.properties.use_global, i.properties.confirm
        self.told = True
        if self.confirm:
            return context.window_manager.invoke_confirm(self, event, title="Delete selected objects?", confirm_text="Delete")
        return self.execute(context)

    def execute(self, context):
        obs = context.selected_objects
        if not obs:
            return {'CANCELLED'}
        n = len(obs)
        bpy.data.batch_remove(together(obs, self.use_global))
        del obs
        r = bpy.ops.object.delete('EXEC_DEFAULT', use_global=self.use_global)
        if r == {'FINISHED'} and getattr(self, "told", False):
            self.report({'INFO'}, f"Deleted {n} object(s)")
        return r


def register():
    bpy.utils.register_class(SURFCORE_OT_delete_picked)
    kc = bpy.context.window_manager.keyconfigs.addon
    if kc:
        km = kc.keymaps.new(name="Object Mode", space_type='EMPTY')
        for key in KEYS:
            for shift in (False, True):
                kmi = km.keymap_items.new("surfcore.delete_picked", key, 'PRESS', shift=shift)
                kmi.properties.key = True
                _keymaps.append((km, kmi))


def unregister():
    for km, kmi in _keymaps:
        try:
            km.keymap_items.remove(kmi)
        except (ReferenceError, RuntimeError):
            pass
    _keymaps.clear()
    bpy.utils.unregister_class(SURFCORE_OT_delete_picked)
