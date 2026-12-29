# SPDX-License-Identifier: GPL-3.0-or-later
"""Shader Library, Apply Shaders and Shader Editor (Alias: Visualization menu): a basic automotive library of ordinary Blender materials.

From Alias' help (2026 / 2027 reference): the Shader Library lists the shaders with a picture each, by folder, with a search; "drag a shader
onto selected objects" or the Assign to Objects icon assigns it; Apply Shaders assigns the active shader to what is clicked, by Component,
Material, Object or Layer, picks a shader up from geometry and makes it active. The shaders are Surfcore's own (shadernodes.py), written with
Blender's nodes when they are first used; Alias' shader types and its library are not rebuilt.

A material of the library carries `sc_shader` (which one it is): assigned again, the one in the file is taken, edited or not, also under
another name. A copy (Duplicate) is a material of its own. Assigned through cadio.set_display_material: a diagnostic shade that is on stays,
the shader is there when it is switched off. The step in the view (drag and drop) is in shaderdrop.py, the Asset Browser's library in
shaderassets.py."""
import bpy
from bpy.props import BoolProperty, EnumProperty, StringProperty

from . import shadernodes as sn
from . import system
from .nametable import objects_by_name

SHADER_KEY = sn.SHADER_KEY
DEFAULT = "metallic_silver"
NONE = "-"                      # the default shader, made active with Apply Shaders (as Alias' DefaultShader)
KEPT = "sc_kept"                # a shader Surfcore keeps in the file while no object has it


# --------------------------------------------------------------------------- shaders: "<id>" of the library or "=<name>" of a material in the file

def in_file(idn):
    """The material of the file that is the library's shader `idn`, or None."""
    own = [m for m in bpy.data.materials if m.get(SHADER_KEY) == idn and m.library is None]
    name = sn.BY_ID[idn][1]
    return next((m for m in own if m.name == name), own[0] if own else None)      # (a copy made in Blender has the key too)


def material_of(key, make=True):
    """The material for a shader key; a library shader is made when the file does not have it yet."""
    from .units import mm_per_unit
    if key.startswith("="):
        return bpy.data.materials.get(key[1:])
    if key not in sn.BY_ID:
        return None
    m = in_file(key)
    if m is None and make:
        m = sn.make(bpy.data, key, mm_per_unit(bpy.context.scene))
    if m is not None and make:
        sn.set_unit(bpy.data, mm_per_unit(bpy.context.scene))
    return m


def key_of(mat):
    """The shader key of a material."""
    idn = mat.get(SHADER_KEY)
    return idn if idn in sn.BY_ID and in_file(idn) == mat else "=" + mat.name


def name_of(key):
    if key == NONE:
        return "Default Shader"
    if key.startswith("="):
        return key[1:]
    m = in_file(key) if key in sn.BY_ID else None
    return m.name if m is not None else sn.BY_ID[key][1] if key in sn.BY_ID else ""


def current(scene):
    """The key of the current shader (what Apply Shaders assigns)."""
    key = scene.surfcore_shader
    if key.startswith("="):
        return key if key[1:] in bpy.data.materials else DEFAULT
    return key if key in sn.BY_ID or key == NONE else DEFAULT


def keep(mat):
    """The shader stays in the file while no object has it (Alias: until Delete Unused; here Edit > Delete > Clean Up)."""
    if not mat.use_fake_user:
        mat.use_fake_user = True
        mat[KEPT] = True


def _as_made(mat):
    """Is this the library's shader, unchanged? (It is made again whenever it is assigned: no need to keep it.)"""
    from .units import mm_per_unit
    idn = mat.get(SHADER_KEY)
    if idn not in sn.BY_ID or mat.name.split(".")[0] != sn.BY_ID[idn][1]:
        return False

    def values(m):
        return [(n.name, s.identifier, tuple(v) if hasattr(v, "__len__") and not isinstance(v, str) else v)
                for n in m.node_tree.nodes for s in n.inputs if not s.is_linked and hasattr(s, "default_value") for v in (s.default_value,)]
    new = sn.make(bpy.data, idn, mm_per_unit(bpy.context.scene))
    try:
        return values(new) == values(mat)
    finally:
        bpy.data.materials.remove(new)


class keeping:
    """with keeping(obs): shaders the objects lose inside it, and that no other object has, stay in the file (Alias: an unused shader
    stays in the Shader Lister)."""

    def __init__(self, obs):
        self.mats = {m.name: m for m in map(shader_on, obs) if m is not None and m.library is None}.values()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        for m in self.mats:
            if m.users == 0 and not _as_made(m):
                keep(m)
        return False


def numbered(name):
    """The name of a copy as Alias gives it: "name#2", "name#3" ... (of a copy too)."""
    base, sep, n = name.rpartition("#")
    base = base if sep and n.isdigit() else name
    n = 2
    while f"{base}#{n}" in bpy.data.materials:
        n += 1
    return f"{base}#{n}"


def copy_of(src):
    """A copy of a shader: on no object, changed alone."""
    m = src.copy()
    m.name = numbered(src.name)
    if SHADER_KEY in m:
        m["sc_shader_from"] = m[SHADER_KEY]
        del m[SHADER_KEY]
    m.use_fake_user = False
    keep(m)
    return m


# --------------------------------------------------------------------------- which objects take a shader

def takes(ob):
    """Can this object carry a shader: a surface, or a mesh (also Blender's own surfaces and text)?"""
    from .picking import is_reference, kind_of
    if ob is None or ob.get("sc_display") or ob.get("sc_symm_of") or is_reference(ob):
        return False
    kind = kind_of(ob)
    if kind == "MESH":
        return ob.data.library is None
    return kind in ("SURFACE", "SHELL") or (kind == "OTHER" and ob.type in {'FONT', 'META'})


def targets(obs):
    """The objects among `obs` that take a shader: a display counts for its surface, a group for all that is in it."""
    out = {}
    for o in obs:
        if o.get("sc_display") and o.parent is not None:
            o = o.parent
        if o.type == 'EMPTY':
            for c in o.children_recursive:
                if takes(c):
                    out[c.name] = c
        elif takes(o):
            out[o.name] = o
    return list(out.values())


def picked(context):
    return targets(context.selected_objects)


def _set_mesh(ob, mat):
    """All of a mesh drawn with `mat` (Blender's slots; a diagnostic shade on the object's slot stays)."""
    from .cadio import _ours
    me, slots = ob.data, ob.material_slots
    if not len(me.materials):
        me.materials.append(mat)
        if me.users > 1:                        # (others share the mesh: only this object changes)
            slots[0].link = 'OBJECT'
            slots[0].material = mat
            me.materials[0] = None
        return
    for i, s in enumerate(slots):
        if s.link == 'OBJECT' and s.material is not None and _ours(s.material):
            me.materials[i] = mat
        elif s.link == 'OBJECT' or me.users > 1:
            s.link = 'OBJECT'
            s.material = mat
        elif me.materials[i] != mat:
            me.materials[i] = mat


@objects_by_name()
def assign(obs, mat):
    """Give the objects (targets()) the material; returns how many there were."""
    from . import is_surface
    from .cadio import set_display_material
    with keeping(obs):
        for ob in obs:
            if is_surface(ob):
                set_display_material(ob, mat)
            else:
                _set_mesh(ob, mat)
    return len(obs)


@objects_by_name()
def to_default(obs):
    """Back to the plain surface material (Alias' DefaultShader); a mesh to none."""
    from . import is_surface, surface_material
    from .cadio import COLOR_MAT_KEY, set_display_material
    plain = surface_material(False)
    with keeping(obs):
        for ob in obs:
            if is_surface(ob):
                set_display_material(ob, plain)
                ob.pop(COLOR_MAT_KEY, None)
            elif len(ob.data.materials):
                for s in ob.material_slots:
                    if s.link == 'OBJECT':
                        s.material = None
                        s.link = 'DATA'
                ob.data.materials.clear()
    return len(obs)


def shader_on(ob):
    """The material an object was given, whatever diagnostic shade is on; None for the default."""
    from . import display_child, is_surface
    from .cadio import COLOR_MAT_KEY, _ours, own_material
    if ob is None:
        return None
    if ob.get("sc_display"):
        ob = ob.parent
    if is_surface(ob):
        d = display_child(ob)
        return (own_material(d) if d is not None else None) or bpy.data.materials.get(ob.get(COLOR_MAT_KEY, "") or "")
    for s in getattr(ob, "material_slots", ()):
        m = s.material
        if m is not None and _ours(m):
            m = ob.data.materials[0] if len(ob.data.materials) else None
        if m is not None and not _ours(m):
            return m
    return None


_makers = set()


def makes_geometry(idname):
    """Do this tool's new surfaces get the current shader? Those of the Surfaces tab and Surface Offset; not the tools that take surfaces apart or
    copy them (the pieces keep theirs)."""
    if not _makers:
        from .palette import SURFACES
        _makers.update(e[1] for e in SURFACES if len(e) > 1 and str(e[1]).startswith("surfcore."))
        _makers.update(e[2] for e in SURFACES if len(e) > 2 and e[1] == "MENU")
        _makers.add("surfcore.surface_offset")
    return idname in _makers


class for_new_geometry:
    """with for_new_geometry(context, idname): surfaces a tool makes inside it get the current shader (Alias 2027.1: the active one). Only when a
    shader was chosen in this file: until then everything stays as it was."""

    def __init__(self, context, idname):
        scene = context.scene
        self.key = current(scene) if scene.is_property_set("surfcore_shader") and makes_geometry(idname) else NONE
        if scene.surfcore_shader != self.key:               # (its material is no longer in the file)
            self.key = NONE

    def __enter__(self):
        self.had = set(bpy.data.objects.keys()) if self.key != NONE else None
        return self

    def __exit__(self, kind, *_exc):
        if self.had is None or kind is not None:
            return False
        from . import is_surface
        obs = [o for o in bpy.data.objects if o.name not in self.had and is_surface(o) and takes(o) and shader_on(o) is None]
        mat = material_of(self.key) if obs else None
        if mat is not None:
            assign(obs, mat)
        return False


def said(n):
    return f"{n} picked surface{'s' if n != 1 else ''}"


def give(op, context, key, obs=None):
    """Assign a shader to the picked objects (or `obs`) and make it the current one; the report of an operator."""
    obs = picked(context) if obs is None else obs
    if not obs:
        context.scene.surfcore_shader = key
        op.report({'INFO'}, f"{name_of(key)} is the current shader. Nothing is picked: pick surfaces and click it again, drag it onto a "
                            "surface, or use Apply Shaders")
        return {'FINISHED'}
    if key == NONE:
        n = to_default(obs)
        context.scene.surfcore_shader = key
        op.report({'INFO'}, f"Default Shader: {n} object{'s' if n != 1 else ''}")
        redraw(context)
        return {'FINISHED'}
    mat = material_of(key)
    if mat is None:
        op.report({'WARNING'}, "This shader is no longer in the file")
        return {'CANCELLED'}
    n = assign(obs, mat)
    context.scene.surfcore_shader = key
    from .cadio import diagnostic_shade_on
    hidden = " (a diagnostic shade is on: it shows when that is switched off)" if diagnostic_shade_on(context.scene) else ""
    op.report({'INFO'}, f"{mat.name}: {n} object{'s' if n != 1 else ''}{hidden}")
    redraw(context)
    return {'FINISHED'}


def redraw(context):
    for w in context.window_manager.windows:
        for a in w.screen.areas:
            if a.type in {'VIEW_3D', 'PROPERTIES', 'NODE_EDITOR'}:
                a.tag_redraw()


# --------------------------------------------------------------------------- operators

class SURFCORE_OT_shader_assign(bpy.types.Operator):
    """Assign the shader to the picked surfaces, meshes and groups; with nothing picked it becomes the current shader"""
    bl_idname = "surfcore.shader_assign"
    bl_label = "Assign Shader"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    shader: StringProperty(name="Shader", options={'HIDDEN', 'SKIP_SAVE'}, description="Id in the library, or = and the name of a material")

    def execute(self, context):
        return give(self, context, self.shader or current(context.scene))


class SURFCORE_OT_shader_default(bpy.types.Operator):
    """Take the shader off the picked objects: back to the default shader"""
    bl_idname = "surfcore.shader_default"
    bl_label = "Default Shader"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        obs = picked(context)
        if not obs:
            self.report({'INFO'}, "Default Shader: pick the surfaces first")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Default shader: {to_default(obs)} object(s)")
        redraw(context)
        return {'FINISHED'}


class SURFCORE_OT_shader_pick_up(bpy.types.Operator):
    """Make the shader of the picked object the current one"""
    bl_idname = "surfcore.shader_pick_up"
    bl_label = "Pick Up Shader"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        act = context.view_layer.objects.active
        obs = picked(context)
        ob = act if act in obs else (obs[0] if obs else None)
        if ob is None:
            self.report({'INFO'}, "Pick Up Shader: pick an object that has the shader")
            return {'CANCELLED'}
        m = shader_on(ob)
        if m is None:
            self.report({'INFO'}, f"{ob.name} has the default shader")
            return {'CANCELLED'}
        context.scene.surfcore_shader = key_of(m)
        self.report({'INFO'}, f"{m.name} is the current shader")
        redraw(context)
        return {'FINISHED'}


class SURFCORE_OT_shader_duplicate(bpy.types.Operator):
    """Copy the current shader: the copy becomes the current one, no object gets it (assign it with Assign to Picked)"""
    bl_idname = "surfcore.shader_duplicate"
    bl_label = "Duplicate Shader"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        src = material_of(current(context.scene))
        if src is None:
            self.report({'INFO'}, "Duplicate Shader: the default shader has no copy, use New Shader")
            return {'CANCELLED'}
        m = copy_of(src)
        context.scene.surfcore_shader = "=" + m.name
        self.report({'INFO'}, f"{m.name}: a copy, now the current shader")
        redraw(context)
        return {'FINISHED'}


class SURFCORE_OT_shader_new(bpy.types.Operator):
    """A new, plain shader: it becomes the current one, no object gets it (assign it with Assign to Picked)"""
    bl_idname = "surfcore.shader_new"
    bl_label = "New Shader"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        m = bpy.data.materials.new("Shader" if "Shader" not in bpy.data.materials else numbered("Shader"))
        if m.node_tree is None:
            m.use_nodes = True
        keep(m)
        context.scene.surfcore_shader = "=" + m.name
        self.report({'INFO'}, f"{m.name}: a new shader, now the current one")
        redraw(context)
        return {'FINISHED'}


class SURFCORE_OT_shader_delete(bpy.types.Operator):
    """Delete the current shader: the objects that have it get the default shader, which becomes the current one"""
    bl_idname = "surfcore.shader_delete"
    bl_label = "Delete Shader"
    bl_options = {'REGISTER', 'UNDO'}

    def invoke(self, context, event):
        key = current(context.scene)
        if material_of(key, make=False) is None:
            return self.execute(context)
        return context.window_manager.invoke_confirm(self, event, title="Delete Shader", message=f"OK to delete the shader {name_of(key)}?",
                                                     confirm_text="Delete")

    def execute(self, context):
        from . import is_surface
        key = current(context.scene)
        m = material_of(key, make=False)
        if m is None or m.library is not None:
            self.report({'INFO'}, "Delete Shader: " + ("the default shader stays" if key == NONE else f"{name_of(key)} is not in the file"))
            return {'CANCELLED'}
        name = m.name
        with objects_by_name():
            obs = [o for o in bpy.data.objects if is_surface(o) and shader_on(o) == m]
        to_default(obs)
        bpy.data.materials.remove(m)                    # (takes it off the meshes too)
        context.scene.surfcore_shader = NONE
        self.report({'INFO'}, f"{name} is deleted" + (f"; {len(obs)} surface{'s have' if len(obs) != 1 else ' has'} the default shader" if obs else ""))
        redraw(context)
        return {'FINISHED'}


class SURFCORE_OT_shader_pick_objects(bpy.types.Operator):
    """Pick the objects that have the current shader, instead of what is picked"""
    bl_idname = "surfcore.shader_pick_objects"
    bl_label = "Pick Objects"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from .picking import is_templated
        key = current(context.scene)
        m = material_of(key, make=False)
        obs = [o for o in context.visible_objects if takes(o) and not is_templated(o) and shader_on(o) == m] if m is not None or key == NONE else []
        pick_only(context, obs)
        self.report({'INFO'}, f"{name_of(key)}: {len(obs)} object{'s' if len(obs) != 1 else ''}")
        return {'FINISHED'}


def pick_only(context, obs):
    """Pick these objects and nothing else."""
    from . import remember_selection
    for o in context.selected_objects:
        o.select_set(False)
    for o in obs:
        o.select_set(True)
    context.view_layer.objects.active = obs[0] if obs else None
    remember_selection(context.view_layer)


class SURFCORE_OT_shader_reset(bpy.types.Operator):
    """Give the current shader the library's values again, on all objects that have it"""
    bl_idname = "surfcore.shader_reset"
    bl_label = "Library Values"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from .units import mm_per_unit
        m = material_of(current(context.scene), make=False)
        idn = None if m is None else m.get(SHADER_KEY) or m.get("sc_shader_from")
        if idn not in sn.BY_ID:
            self.report({'INFO'}, "This shader is not from the library")
            return {'CANCELLED'}
        name, copy = m.name, SHADER_KEY not in m
        new = sn.make(bpy.data, idn, mm_per_unit(context.scene))
        if copy:
            del new[SHADER_KEY]
            new["sc_shader_from"] = idn
        new.use_fake_user = m.use_fake_user
        m.user_remap(new)
        bpy.data.materials.remove(m)
        new.name = name
        self.report({'INFO'}, f"{name}: the library's values")
        redraw(context)
        return {'FINISHED'}


_before = {}                    # view -> its shading type before Material Preview


class SURFCORE_OT_shader_preview(bpy.types.Operator):
    """Show this 3D view in Material Preview, or the way it was before; nothing else of the view changes"""
    bl_idname = "surfcore.shader_preview"
    bl_label = "Material Preview"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        from . import DIAG_SHADES
        from .shadeviews import key
        area = context.area
        if area is None or area.type != 'VIEW_3D':
            return {'CANCELLED'}
        sh = area.spaces.active.shading
        if any(getattr(context.scene, p, False) for p in DIAG_SHADES):
            self.report({'INFO'}, "A diagnostic shade is on and has set the view: switch it off first")   # (it puts the view back itself)
            return {'CANCELLED'}
        if sh.type == 'MATERIAL':
            sh.type = _before.pop(key(area), 'SOLID')
        else:
            _before[key(area)] = sh.type
            sh.type = 'MATERIAL'
        return {'FINISHED'}


def _front(area):
    """The sidebar's Surfacing tab in front (a sidebar that was closed has its tabs only after it was drawn)."""
    tries = [10]

    def later():
        tries[0] -= 1
        try:
            next(r for r in area.regions if r.type == 'UI').active_panel_category = "Surfacing"
        except (TypeError, AttributeError):
            return 0.1 if tries[0] > 0 else None
        except (ReferenceError, StopIteration):
            pass
        return None
    bpy.app.timers.register(later, first_interval=0.05)


class SURFCORE_OT_shader_library(bpy.types.Operator):
    """Shader Library: open or close the library of shaders (swatches in the sidebar; along the view too, once it is in the Asset Libraries)"""
    bl_idname = "surfcore.shader_library"
    bl_label = "Shader Library"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        from .shaderassets import installed, show_shelf, views
        wm = context.window_manager
        wm.surfcore_shader_panel = on = not wm.surfcore_shader_panel
        area = context.area if context.area is not None and context.area.type == 'VIEW_3D' else None
        if on and area is not None:
            area.spaces.active.show_region_ui = True
            _front(area)
        if on and installed(context):
            show_shelf(context, area)
        for a in views(context):
            a.tag_redraw()
        return {'FINISHED'}


class SURFCORE_OT_shader_editor(bpy.types.Operator):
    """Shader Editor: the picked object's shader (else the current one) in Blender's Shader Editor, in a window of its own"""
    bl_idname = "surfcore.shader_editor"
    bl_label = "Shader Editor"
    bl_options = {'INTERNAL'}

    material: StringProperty(options={'HIDDEN', 'SKIP_SAVE'}, description="The material to show, instead of the picked object's")

    def execute(self, context):
        obs = [] if self.material else picked(context)
        m = bpy.data.materials.get(self.material) if self.material else shader_on(obs[0]) if obs else None
        if m is None:
            m = material_of(current(context.scene), make=not obs)
        if m is None or m.node_tree is None:
            self.report({'INFO'}, "Shader Editor: the picked object has the default shader")
            return {'CANCELLED'}
        wm = context.window_manager
        win = next((w for w in wm.windows if w.parent is not None and len(w.screen.areas) == 1 and w.screen.areas[0].type == 'NODE_EDITOR'
                    and w.screen.areas[0].ui_type == 'ShaderNodeTree'), None)
        if win is None:
            if bpy.app.background:
                return {'CANCELLED'}
            before = {w.as_pointer() for w in wm.windows}
            bpy.ops.wm.window_new()
            win = next((w for w in wm.windows if w.as_pointer() not in before), None)
            if win is None:
                return {'CANCELLED'}
        area = max(win.screen.areas, key=lambda a: a.width * a.height)
        area.ui_type = 'ShaderNodeTree'
        sp = area.spaces.active
        sp.shader_type, sp.pin = 'OBJECT', True
        sp.node_tree = m.node_tree
        self.report({'INFO'}, f"Shader Editor: {m.name}")               # (the window itself cannot be made to say it)

        def frame(area=area, win=win):
            try:
                r = next(r for r in area.regions if r.type == 'WINDOW')
                with bpy.context.temp_override(window=win, area=area, region=r):
                    bpy.ops.node.view_all()
            except (ReferenceError, RuntimeError, StopIteration):
                pass
        bpy.app.timers.register(frame, first_interval=0.3)
        return {'FINISHED'}


# --------------------------------------------------------------------------- the list of swatches

FILE = "FILE"                   # the category of the materials in the file
_items = {"list": [], "all": [], "drawing": False}
_swatch = {}


def swatch(idn):
    """icon_value of a library shader's picture."""
    from .icons import icon
    if idn not in _swatch or not _swatch[idn]:
        _swatch[idn] = icon("shader " + idn)
    return _swatch[idn]


def file_materials():
    """The materials of the file that can be assigned (not Surfcore's shades), by name."""
    from .cadio import _ours
    return sorted((m for m in bpy.data.materials if not _ours(m) and not m.is_grease_pencil), key=lambda m: m.name.lower())


def listed(wm):
    """[(key, name, icon)] of the shaders the panel lists: the category's, or everything the search text is in."""
    text, cat = wm.surfcore_shader_search.strip().lower(), wm.surfcore_shader_category
    out = []
    if text or cat != FILE:
        cats = dict(sn.CATEGORIES)
        for idn, name, c, *_rest in sn.SHADERS:
            if all(w in f"{name} {cats[c]}".lower() for w in text.split()) if text else c == cat:
                out.append((idn, name, swatch(idn)))
    if text or cat == FILE:
        for m in file_materials():
            if (not text or all(w in m.name.lower() for w in text.split())) and not (text and m.get(SHADER_KEY) in sn.BY_ID):
                out.append(("=" + m.name, m.name, bpy.types.UILayout.icon(m)))
    return out[:200]


NUMBER = {s[0]: i + 1 for i, s in enumerate(sn.SHADERS)}


def _entries(self, _context):
    if _items["drawing"]:
        return _items["list"]
    new = [(k, n, (f"{n}: {sn.NOTES[k]}.\nClick" if k in sn.NOTES else f"{n}: click") + " = assign to the picked surfaces, drag = onto a surface in the view",
            ic, NUMBER.get(k, 1000 + i))
           for i, (k, n, ic) in enumerate(listed(self))]
    if new != _items["list"]:
        _items["list"] = new                    # (Blender keeps no copy of the texts)
    return _items["list"] or [("", "", "", 0, 0)]


def _get(self):
    key = current(bpy.context.scene)
    return next((i[4] for i in _entries(self, None) if i[0] == key), 0)


def _set(self, value):
    self["pressed"] = next((i[0] for i in _entries(self, None) if i[4] == value), "")


def _pressed(self, _context):
    """A swatch was pressed (Blender tells it at the press of the button): what follows, click or drag, is shaderdrop.py's step."""
    key = self.get("pressed", "")
    if key:
        bpy.ops.surfcore.shader_drag('INVOKE_DEFAULT', shader=key)


def _all_entries(self, _context):
    if not _items["all"] or not _items["all"][0][3]:
        _items["all"] = [(s[0], s[1], f"{s[1]}: {sn.NOTES[s[0]]}" if s[0] in sn.NOTES else s[1], swatch(s[0]), NUMBER[s[0]]) for s in sn.SHADERS]
    return _items["all"]


def _all_get(_self):
    key = current(bpy.context.scene)
    if key == NONE:
        return 0
    if key.startswith("="):
        m = bpy.data.materials.get(key[1:])
        key = (m.get("sc_shader_from") if m is not None else None) or DEFAULT
    return NUMBER.get(key, 1)


def _all_set(self, value):
    self["chosen"] = sn.SHADERS[value - 1][0]


def _chosen(self, _context):
    key = self.get("chosen", "")
    if key:
        bpy.ops.surfcore.shader_assign('INVOKE_DEFAULT', True, shader=key)


VALUES = ("Base Color", "Metallic", "Roughness", "Coat Weight", "Coat Roughness", "Sheen Weight", "Emission Color", "Emission Strength", "Alpha")
SKIP_GROUPS = {"Surfcore Position", "Surfcore Fade"}


def values_of(mat):
    """[(heading, input)] of a material that the panel shows: the colour first, then what its groups and the Principled BSDF take."""
    out, seen = [], set()
    first = sn.color_socket(mat)
    tree = mat.node_tree
    if tree is None:
        return out
    if first is not None:
        out.append(("Color", first))
        seen.add(first.as_pointer())
    nodes = [n for n in tree.nodes if n.type == 'GROUP' and n.node_tree is not None and n.node_tree.name.split(".")[0] not in SKIP_GROUPS]
    nodes += [n for n in tree.nodes if n.type == 'BSDF_PRINCIPLED']
    plain = SHADER_KEY not in mat and "sc_shader_from" not in mat
    for n in nodes:
        for s in n.inputs:
            if s.is_linked or not s.enabled or s.hide or not hasattr(s, "default_value") or s.as_pointer() in seen:
                continue
            if n.type == 'BSDF_PRINCIPLED':
                if s.name not in VALUES or (not plain and s.name in ("Alpha", "Emission Color", "Emission Strength", "Sheen Weight")
                                            and not n.inputs["Emission Strength"].default_value):
                    continue
            out.append((s.name, s))
    return out


def out_of_step(mat):
    """The shader's colour when Solid view and the export's colour (diffuse_color) do not show it, else None."""
    s = sn.color_socket(mat)
    if s is None:
        return None
    c = tuple(s.default_value)[:3]
    return c if max(abs(a - b) for a, b in zip(c, mat.diffuse_color)) > 1e-4 else None


def _in_step():
    """Edited values (here or in Blender's Shader Editor) shown in Solid view too; patterns in the scene's unit."""
    from .units import mm_per_unit
    _step["due"] = False
    for m in bpy.data.materials:
        if (SHADER_KEY in m or "sc_shader_from" in m) and m.library is None:
            c = out_of_step(m)
            if c is not None:
                m.diffuse_color = (*c, m.diffuse_color[3])
    sn.set_unit(bpy.data, mm_per_unit(bpy.context.scene))


_step = {"due": False}


def soon():
    if not _step["due"]:
        _step["due"] = True
        bpy.app.timers.register(_in_step, first_interval=0.05)


def draw_control(layout, context):
    """The Shader Library at the top of the sidebar."""
    if not context.window_manager.surfcore_shader_panel:
        return
    box = layout.box()
    head = box.row(align=True)
    head.label(text="Shader Library", icon='MATERIAL')
    head.operator("surfcore.shader_library", text="", icon='X', emboss=False)
    draw_body(box, context)


def draw_body(box, context):
    from .shaderassets import draw as draw_assets
    from .shaderdrop import holding
    from .units import mm_per_unit
    wm, scene = context.window_manager, context.scene
    row = box.row(align=True)
    row.prop(wm, "surfcore_shader_category", text="")
    row.prop(wm, "surfcore_shader_search", text="", icon='VIEWZOOM')
    entries = [i for i in _entries(wm, context) if i[0]]
    grid = box.grid_flow(columns=1 if wm.surfcore_shader_category == FILE and not wm.surfcore_shader_search else 2, even_columns=True, align=True,
                         row_major=True)
    grid.scale_y = 1.25
    _items["drawing"] = bool(entries)               # (Blender asks for the whole list again at every swatch)
    try:
        for key, name, _tip, pic, _n in entries:
            if holding():
                grid.label(text=name, icon_value=pic)               # (see SURFCORE_OT_shader_drag)
            else:
                grid.prop_enum(wm, "surfcore_shader_press", key, text=name)
    finally:
        _items["drawing"] = False
    if not entries:
        box.label(text="No shader of this name" if wm.surfcore_shader_search else "No shaders in the file yet")
    n = len(context.selected_objects)
    box.label(text="Click: picked surfaces. Drag: into the view" if n else "Drag a shader onto a surface")
    key = current(scene)
    mat = material_of(key, make=False)
    cur = box.box()
    row = cur.row()
    left = row.column()
    left.scale_x = 0.9
    left.template_icon_view(wm, "surfcore_shader_all", show_labels=True, scale=4.0, scale_popup=5.0)
    col = row.column(align=True)
    if mat is not None:
        col.prop(mat, "name", text="")
    else:
        col.label(text=name_of(key))
    col.operator("surfcore.shader_assign", text="Assign to Picked", icon='CHECKMARK').shader = key
    col.operator("surfcore.shader_pick_up", text="Pick Up", icon='EYEDROPPER')
    col.operator("surfcore.shader_pick_objects", text="Pick Objects", icon='RESTRICT_SELECT_OFF')
    pair = col.row(align=True)
    pair.operator("surfcore.shader_new", text="New", icon='ADD')
    pair.operator("surfcore.shader_duplicate", text="Duplicate", icon='DUPLICATE')
    pair.operator("surfcore.shader_delete", text="", icon='TRASH')
    col.operator("surfcore.shader_default", text="Default Shader", icon='X')
    if mat is not None and mat.library is None:
        vals = cur.column(align=True)
        for name, s in values_of(mat):
            vals.prop(s, "default_value", text=name)
        if SHADER_KEY in mat or "sc_shader_from" in mat:
            cur.operator("surfcore.shader_reset", icon='LOOP_BACK')
            nodes = sn.unit_nodes(bpy.data)
            if out_of_step(mat) is not None or any(abs(x.outputs[0].default_value / mm_per_unit(scene) - 1) > 1e-4 for x in nodes):
                soon()
    row = box.row(align=True)
    row.operator("surfcore.apply_shaders", icon='BRUSH_DATA')
    row.prop(wm, "surfcore_shader_by", text="")
    row = box.row(align=True)
    area = context.area
    shown = area is not None and area.type == 'VIEW_3D' and area.spaces.active.shading.type == 'MATERIAL'
    row.operator("surfcore.shader_preview", icon='SHADING_TEXTURE', depress=shown)
    row.operator("surfcore.shader_editor", icon='NODE_MATERIAL')
    draw_assets(box, context)


class SURFCORE_MT_visualization(bpy.types.Menu):
    """Alias' Visualization menu (the commands Surfcore has)"""
    bl_label = "Visualization"
    bl_idname = "SURFCORE_MT_visualization"

    def draw(self, context):
        lay = self.layout
        lay.operator_context = 'INVOKE_DEFAULT'
        lay.operator("surfcore.toggle_shade", text="Hardware Shade")
        lay.separator()
        lay.operator("surfcore.apply_shaders")
        lay.separator()
        lay.operator("surfcore.shader_editor")
        lay.operator("surfcore.shader_library")


def _header_menu(self, context):
    if context.mode == 'OBJECT':
        self.layout.menu("SURFCORE_MT_visualization")


@bpy.app.handlers.persistent
def _on_import(got, *_args):
    """A shader dropped from the Asset Browser or appended: its patterns in this scene's unit."""
    try:
        if any(str(i.id.get(sn.GROUP_KEY, "")).startswith("Position ") for i in got.import_items if isinstance(i.id, bpy.types.NodeTree)):
            soon()
    except Exception as e:
        print(f"surfcore: unit of the appended shaders: {e!r}")


CLASSES = (SURFCORE_OT_shader_assign, SURFCORE_OT_shader_default, SURFCORE_OT_shader_pick_up, SURFCORE_OT_shader_duplicate, SURFCORE_OT_shader_new,
           SURFCORE_OT_shader_delete, SURFCORE_OT_shader_pick_objects, SURFCORE_OT_shader_reset,
           SURFCORE_OT_shader_preview, SURFCORE_OT_shader_library, SURFCORE_OT_shader_editor, SURFCORE_MT_visualization)


def _classes():
    return [c for c in CLASSES if not (system.exchange() and c in (SURFCORE_OT_shader_library, SURFCORE_MT_visualization))]    # (the panel is always there)


def register():
    from . import shaderassets, shaderdrop
    for c in _classes():
        bpy.utils.register_class(c)
    bpy.types.Scene.surfcore_shader = StringProperty(name="Current Shader", default=DEFAULT, options={'HIDDEN'})
    W = bpy.types.WindowManager
    W.surfcore_shader_panel = BoolProperty(name="Shader Library", default=system.exchange())
    W.surfcore_shader_category = EnumProperty(name="Category", items=[(c, n, "", sn.CATEGORY_NUMBER[c]) for c, n in sn.CATEGORIES] + [
        (FILE, "In This File", "The materials of this file, also imported and own ones", sn.CATEGORY_NUMBER[FILE])], default="PAINT_METALLIC")
    W.surfcore_shader_search = StringProperty(name="Search", description="Search all shaders by name or category", options={'TEXTEDIT_UPDATE'})
    W.surfcore_shader_press = EnumProperty(name="Shader", items=_entries, get=_get, set=_set, update=_pressed)
    W.surfcore_shader_all = EnumProperty(name="Shader", description="All shaders with their pictures: a click assigns to the picked surfaces",
                                         items=_all_entries, get=_all_get, set=_all_set, update=_chosen)
    shaderdrop.register()
    shaderassets.register()
    if not system.exchange():
        bpy.types.VIEW3D_MT_editor_menus.append(_header_menu)
    bpy.app.handlers.blend_import_post.append(_on_import)


def unregister():
    from . import shaderassets, shaderdrop
    if not system.exchange():
        bpy.types.VIEW3D_MT_editor_menus.remove(_header_menu)
    if _on_import in bpy.app.handlers.blend_import_post:
        bpy.app.handlers.blend_import_post.remove(_on_import)
    shaderassets.unregister()
    shaderdrop.unregister()
    for p in ("panel", "category", "search", "press", "all"):
        if hasattr(bpy.types.WindowManager, "surfcore_shader_" + p):
            delattr(bpy.types.WindowManager, "surfcore_shader_" + p)
    if hasattr(bpy.types.Scene, "surfcore_shader"):
        del bpy.types.Scene.surfcore_shader
    _swatch.clear()
    _makers.clear()
    _items["all"] = []
    for c in reversed(_classes()):
        bpy.utils.unregister_class(c)
