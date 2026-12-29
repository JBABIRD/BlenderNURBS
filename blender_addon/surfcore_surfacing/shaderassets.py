# SPDX-License-Identifier: GPL-3.0-or-later
"""The Shader Library as a Blender asset library: its materials marked as assets, with catalogues and pictures, for the Asset Browser and for a
shelf of swatches along the bottom of the 3D view.

Blender shows assets only of the libraries listed in the Preferences (File Paths > Asset Libraries); an extension cannot bring one along
otherwise. So the user adds it with the button "Add to Asset Libraries": it writes shaders.blend and the catalogue file into the extension's own
user folder and adds that folder to the list; "Remove" takes the entry out again (the folder stays). Nothing is written or changed before.

From the shelf a swatch dragged into the view goes the way of the panel's swatches (shaderdrop.py: onto all picked surfaces). A drop from the
Asset Browser is Blender's own: it gives the material to the one object under the mouse."""
import json
import os

import bpy

from . import shadernodes as sn
from . import system

NAME = "Surfcore Shaders"
TAG = "surfcore shader"
BLEND = "shaders.blend"
STAMP = "made.json"
# (what Blender hands an operator started from a shelf: bpy.types.AssetWeakReference)
LIBRARY_TYPES = [("ALL", "All", "", 2), ("LOCAL", "Current File", "", 1), ("ESSENTIALS", "Essentials", "", 3), ("CUSTOM", "Custom", "", 100)]
SPACE = "6f0d5b1c-5c0e-4c52-9d0b-0000000000"         # + two digits: the ids of the catalogues (they must stay the same)


def folder(create=False):
    return bpy.utils.extension_path_user(__package__, path="shader_library", create=create)


def catalogue(cid):
    return SPACE + "%02x" % (sn.CATEGORY_NUMBER[cid] + 1)


def _entry(context):
    try:
        here = os.path.normcase(os.path.normpath(folder()))
    except ValueError:                                  # (not running as an extension)
        return None
    return next((lib for lib in context.preferences.filepaths.asset_libraries
                 if lib.path and os.path.normcase(os.path.normpath(bpy.path.abspath(lib.path))) == here), None)


def installed(context):
    return _entry(context) is not None


def recipe():
    """What the library's file was made from: it is written again when a new version of the add-on has other shaders."""
    import hashlib
    with open(sn.__file__, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:16]


def _stamp(path):
    st = os.stat(path)
    return [st.st_size, int(st.st_mtime)]


def write(where=None):
    """Write the asset library; returns "" or why not. A file that somebody changed since it was written is left as it is."""
    where = where or folder(create=True)
    path, note = os.path.join(where, BLEND), os.path.join(where, STAMP)
    if os.path.exists(path):
        try:
            with open(note, encoding="utf-8") as f:
                old = json.load(f)
        except (OSError, ValueError):
            old = {}
        if old.get("file") != _stamp(path):
            return "its file was changed by hand and stays as it is"
        if old.get("recipe") == recipe():
            return ""
    with open(os.path.join(where, "blender_assets.cats.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("# Catalogues of the Surfcore shaders\n\nVERSION 1\n\n")
        for cid, name in sn.CATEGORIES:
            f.write(f"{catalogue(cid)}:Surfcore/{name}:Surfcore-{name.replace(' ', '-')}\n")
    with bpy.data.temp_data() as data:
        mats = set()
        for idn, name, cid, *_rest in sn.SHADERS:
            m = sn.make(data, idn, 1000.0)
            m.asset_mark()
            m.asset_data.catalog_id = catalogue(cid)
            m.asset_data.description = f"{name} (Surfcore Shader Library)" + (f": {sn.NOTES[idn]}" if idn in sn.NOTES else "")
            m.asset_data.license = "GPL-3.0-or-later"
            m.asset_data.tags.new(TAG)
            picture(m, idn)
            mats.add(m)
        data.libraries.write(path, mats, fake_user=True, compress=True)
    with open(note, "w", encoding="utf-8") as f:
        json.dump({"recipe": recipe(), "file": _stamp(path)}, f)
    return ""


def picture(mat, idn):
    """The swatch as the asset's preview."""
    from .icons import pixels
    got = pixels("shader " + idn)
    if got is None:
        return
    size, px = got
    p = mat.preview_ensure()
    p.image_size = size
    p.image_pixels_float.foreach_set(px)


def of_asset(identifier, library=""):
    """The shader key of an asset ("shaders.blend/Material/Chrome"); a material that somebody else put into the library is appended."""
    parts = identifier.replace("\\", "/").split("/")
    name = parts[-1]
    idn = next((s[0] for s in sn.SHADERS if s[1] == name), None)
    if idn is not None and parts[0] == BLEND:
        return idn
    have = bpy.data.materials.get(name)
    if have is not None:
        return "=" + name
    path = os.path.join(folder(), *parts[:-2])
    if not os.path.isfile(path):
        return ""
    with bpy.data.libraries.load(path) as (src, dst):
        dst.materials = [n for n in src.materials if n == name]
    return "=" + dst.materials[0].name if dst.materials and dst.materials[0] is not None else ""


class SURFCORE_OT_shader_assets(bpy.types.Operator):
    """Add the shaders to Blender's Asset Libraries (Preferences > File Paths), or take them out: they then stand in the Asset Browser and in a
    shelf along the bottom of the 3D view, with large pictures to drag onto surfaces"""
    bl_idname = "surfcore.shader_assets"
    bl_label = "Shaders in the Asset Libraries"
    bl_options = {'INTERNAL'}

    add: bpy.props.BoolProperty(default=True, options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):
        libs, lib = context.preferences.filepaths.asset_libraries, _entry(context)
        if not self.add:
            if lib is not None:
                libs.remove(lib)
            for a in views(context):
                a.tag_redraw()
            self.report({'INFO'}, f"{NAME}: taken out of the Asset Libraries")
        else:
            try:
                why = write()
            except (OSError, RuntimeError, ValueError) as e:
                self.report({'WARNING'}, f"{NAME}: the library could not be written: {e}")
                return {'CANCELLED'}
            if lib is None:
                lib = libs.new(name=NAME, directory=folder())
                lib.import_method = 'APPEND'                 # (linked or packed ones could not be edited; 5.2 takes no 'APPEND_REUSE' here)
            show_shelf(context)
            self.report({'INFO'}, f"{NAME}: {len(sn.SHADERS)} materials in the Asset Libraries" + (f" ({why})" if why else ""))
        context.preferences.is_dirty = True
        return {'FINISHED'}


def views(context):
    return [a for w in context.window_manager.windows for a in w.screen.areas if a.type == 'VIEW_3D']


def show_shelf(context, only=None):
    """Open the shelf in the 3D views (or `only` one). Blender lets the switch be set only once the view has been drawn with a shelf to show
    (VIEW3D_AST_surfcore_shaders.poll), so a little later; when it is closed again, the shelf goes with its poll."""
    todo, tries = [a.spaces.active for a in ([only] if only is not None else views(context))], [20]

    def later():
        tries[0] -= 1
        for sp in list(todo):
            try:
                sp.show_region_asset_shelf = True
                todo.remove(sp)
            except AttributeError:
                pass
            except ReferenceError:
                todo.remove(sp)
        return 0.1 if todo and tries[0] > 0 else None
    for a in views(context):
        a.tag_redraw()
    bpy.app.timers.register(later, first_interval=0.1)


class VIEW3D_AST_surfcore_shaders(bpy.types.AssetShelf):
    """The swatches along the bottom of the 3D view"""
    bl_idname = "VIEW3D_AST_surfcore_shaders"
    bl_space_type = 'VIEW_3D'
    bl_options = {'STORE_ENABLED_CATALOGS_IN_PREFERENCES'}
    bl_activate_operator = "SURFCORE_OT_shader_shelf_click"
    bl_drag_operator = "SURFCORE_OT_shader_drag"
    bl_default_preview_size = 80

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and context.window_manager.surfcore_shader_panel and installed(context)

    @classmethod
    def asset_poll(cls, asset):
        return asset.id_type == 'MATERIAL' and any(t.name == TAG for t in asset.metadata.tags)

    @classmethod
    def draw_context_menu(cls, _context, _asset, layout):
        layout.operator("surfcore.apply_shaders")
        if not system.exchange():
            layout.operator("surfcore.shader_library", text="Close the Shader Library")


class SURFCORE_OT_shader_shelf_click(bpy.types.Operator):
    """Assign the shader to the picked surfaces; with nothing picked it becomes the current shader"""
    bl_idname = "surfcore.shader_shelf_click"
    bl_label = "Assign Shader"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    asset_library_type: bpy.props.EnumProperty(items=LIBRARY_TYPES, options={'HIDDEN', 'SKIP_SAVE'})
    asset_library_identifier: bpy.props.StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    relative_asset_identifier: bpy.props.StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):
        from .shaderlib import give
        key = of_asset(self.relative_asset_identifier)
        return give(self, context, key) if key else {'CANCELLED'}


def draw(layout, context):
    """The panel's last row."""
    row = layout.row(align=True)
    if installed(context):
        sp = context.space_data
        if sp is not None and sp.type == 'VIEW_3D':
            sub = row.row(align=True)
            sub.enabled = not sp.is_property_readonly("show_region_asset_shelf")
            sub.prop(sp, "show_region_asset_shelf", text="Shelf in the View", toggle=True, icon='ASSET_MANAGER')
        row.operator("surfcore.shader_assets", text="", icon='X').add = False
    else:
        row.operator("surfcore.shader_assets", text="Add to Asset Libraries (Shelf)", icon='ASSET_MANAGER').add = True


CLASSES = (SURFCORE_OT_shader_assets, SURFCORE_OT_shader_shelf_click, VIEW3D_AST_surfcore_shaders)


def _renew():
    """After an update of the add-on: the library's file is written again when its shaders have changed."""
    try:
        if installed(bpy.context):
            why = write()
            if why:
                print(f"surfcore: shader library: {why}")
    except Exception as e:
        print(f"surfcore: shader library: {e!r}")


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    if not bpy.app.background:
        bpy.app.timers.register(_renew, first_interval=3.0)


def unregister():
    if bpy.app.timers.is_registered(_renew):
        bpy.app.timers.unregister(_renew)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
