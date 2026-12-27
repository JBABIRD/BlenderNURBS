# SPDX-License-Identifier: GPL-3.0-or-later
"""Real lengths: tool defaults and settings are lengths in the world (Alias works in mm), not bare
Blender-unit numbers. One Blender unit is `scale_length` metres (Scene Properties > Units > Unit
Scale), so a 10 mm default is 0.01 units in a default scene and 10 units with Unit Scale 0.001.

* Operator options with unit='LENGTH' keep their declared default as metres. When a tool starts
  (invoke), every such option not passed explicitly is set from the last real length used in
  this session, or from that default, in the current scene's units. After a run the value is
  remembered in metres. Blender's own memory of these options is switched off (SKIP_SAVE): it
  stores bare numbers, which would be wrong after a change of Unit Scale.
* Scene settings use `real_length_property`: stored in metres, shown and edited in scene units.
"""

import bpy

_memory = {}        # (bl_idname, option) -> metres


def scale(scene=None):
    """Metres per Blender unit (Unit Scale, rounded: Blender stores it as float32)."""
    s = (scene or bpy.context.scene).unit_settings.scale_length
    return float(f"{s:.7g}")


def mm_per_unit(scene=None):
    return 1000.0 * scale(scene)


def to_units(metres, scene=None):
    if hasattr(metres, "__len__"):                  # (a point, see sc_length_vectors)
        return tuple(x / scale(scene) for x in metres)
    return metres / scale(scene)


def to_metres(units, scene=None):
    if hasattr(units, "__len__"):
        return tuple(x * scale(scene) for x in units)
    return units * scale(scene)


def real_length_property(key, default_m, **kw):
    """FloatProperty for Scene / PropertyGroup settings that holds a real length (metres in the
    custom property `key`) and shows it in the scene's units."""
    def _scene(self):
        idd = getattr(self, "id_data", None)
        return idd if isinstance(idd, bpy.types.Scene) else bpy.context.scene

    def get(self):
        return self.get(key, default_m) / scale(_scene(self))

    def set_(self, value):
        self[key] = value * scale(_scene(self))

    return bpy.props.FloatProperty(get=get, set=set_, unit='LENGTH', **kw)


def _length_options(cls):
    """The length options of a tool; points only where the class names them in sc_length_vectors."""
    out, vectors = {}, getattr(cls, "sc_length_vectors", ())
    for name, ann in cls.__dict__.get("__annotations__", {}).items():
        fn = getattr(ann, "function", None)
        kw = getattr(ann, "keywords", None)
        if fn is bpy.props.FloatProperty and kw and kw.get("unit") == 'LENGTH' and "get" not in kw or name in vectors:
            out[name] = (ann, kw)
    return out


_filling = [0]


class filling_defaults:
    """While a tool's options get their defaults: options that move each other (update callbacks, `filling()`) must
    not react, or a default would change a value the caller gave."""

    def __enter__(self):
        _filling[0] += 1

    def __exit__(self, *_exc):
        _filling[0] -= 1


def filling():
    return _filling[0] > 0


_filled = {}            # bl_idname -> the length options real_lengths filled in for the running call (not given by the caller)
_invoking = set()


def filled(op, name):
    """True when the running call of `op` got its length option `name` from real_lengths (remembered or declared default),
    not from its caller."""
    idname = op.bl_idname
    if "_OT_" in idname:                            # (an operator instance reads SURFCORE_OT_name)
        head, tail = idname.split("_OT_", 1)
        idname = head.lower() + "." + tail
    return name in _filled.get(idname, ())


def real_lengths(cls):
    """Give an operator class real-length defaults (see the module docstring). Call last, after
    every other change to the class's invoke/execute, before registration."""
    opts = _length_options(cls)
    if not opts:
        return cls
    ann = dict(cls.__dict__["__annotations__"])
    defaults = {}
    for name, (a, kw) in opts.items():
        kw = dict(kw)
        defaults[name] = kw.get("default", 0.0)
        kw["options"] = set(kw.get("options", set())) | {'SKIP_SAVE'}
        ann[name] = a.function(**kw)
    cls.__annotations__ = ann
    idname = cls.bl_idname
    orig_invoke = getattr(cls, "invoke", None)
    orig_execute = cls.execute

    def invoke(self, context, event):
        got = set()
        with filling_defaults():
            for name, d in defaults.items():
                if not self.properties.is_property_set(name):
                    setattr(self, name, to_units(_memory.get((idname, name), d), context.scene))
                    got.add(name)
        _filled[idname] = got
        _invoking.add(idname)
        try:
            if orig_invoke is not None:
                return orig_invoke(self, context, event)
            return self.execute(context)
        finally:
            _invoking.discard(idname)

    def execute(self, context):
        # called from a script with EXEC (invoke skipped) and the option not given: its declared
        # default (metres) in scene units, as invoke would set it (invoke and the options window's
        # redo always have the option set, so they are not touched)
        got = set(_filled.get(idname, ())) if idname in _invoking else set()
        with filling_defaults():
            for name, d in defaults.items():
                if not self.properties.is_property_set(name):
                    setattr(self, name, to_units(d, context.scene))
                    got.add(name)
        _filled[idname] = got
        res = orig_execute(self, context)
        if 'FINISHED' in res:
            for name in defaults:
                _memory[(idname, name)] = to_metres(getattr(self, name), context.scene)
        return res

    invoke.__doc__ = getattr(orig_invoke, "__doc__", None)
    execute.__doc__ = orig_execute.__doc__
    cls.invoke = invoke
    cls.execute = execute
    cls._sc_length_defaults = defaults
    return cls


def apply_memory(op, context, idname):
    """Set every length option of `op` that is not set yet from the session memory (or its
    declared default), in scene units: what real_lengths' invoke does, for the options box."""
    with filling_defaults():
        for name, d in getattr(type(op), "_sc_length_defaults", {}).items():
            if not op.properties.is_property_set(name):
                setattr(op, name, to_units(_memory.get((idname, name), d), context.scene))


def remember_length(idname, name, units_value, scene=None):
    _memory[(idname, name)] = to_metres(units_value, scene)


class SURFCORE_OT_mm_scene(bpy.types.Operator):
    """Millimetre scene, as Alias: 1 Blender unit = 1 mm (Unit Scale 0.001, lengths shown in mm) and the 3D views'
    clip range widened to 1 mm .. 100 m so parts in millimetres are not cut away. The geometry is not changed"""
    bl_idname = "surfcore.mm_scene"
    bl_label = "Millimetre Scene"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        us = context.scene.unit_settings
        old = scale(context.scene)
        us.system = 'METRIC'
        us.scale_length = 0.001
        us.length_unit = 'MILLIMETERS'
        from .shadernodes import set_unit
        set_unit(bpy.data, 1.0)                 # (the patterns of the Shader Library's materials keep their real size)
        for w in context.window_manager.windows:
            for a in w.screen.areas:
                if a.type == 'VIEW_3D':
                    sp = a.spaces.active
                    sp.clip_start, sp.clip_end = 1.0, 100000.0
                    a.tag_redraw()
        note = "" if abs(old - 0.001) < 1e-12 else \
            f" (was {old:g} m per unit: existing geometry now reads {old / 0.001:g} times smaller in real size)"
        self.report({'INFO'}, "Millimetre scene: 1 unit = 1 mm" + note)
        return {'FINISHED'}


def register():
    bpy.utils.register_class(SURFCORE_OT_mm_scene)


def unregister():
    bpy.utils.unregister_class(SURFCORE_OT_mm_scene)
