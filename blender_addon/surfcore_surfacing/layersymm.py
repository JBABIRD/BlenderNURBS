# SPDX-License-Identifier: GPL-3.0-or-later
"""Layers > Symmetry, after Alias 2027 (menu: On, Off, Set Symmetry Plane, Create Symmetric Geometry; Suspend Symmetry
Display).

Alias' tool clips: On / Off "Toggles the automatic display of symmetrical halves of objects on the layer";
Set Symmetry Plane "the plane across which the automatic symmetrical halves ... will be displayed"; Create Symmetric
Geometry "Creates real objects from the automatically displayed symmetrical halves"; Suspend Symmetry Display
"Temporarily suspends the display of layer symmetry".

A layer is a collection (as Pick by Layer). Its symmetrical half is an empty instancing the collection, scaled by -1
across the plane through the origin (X, Y or Z = 0; Surfcore's default Y = 0, the XZ plane): Blender draws it live and
shaded as the objects change. The empties live in the collection "Surfcore Symmetry", are not pickable and are not
exported. Create Symmetric Geometry makes real mirrored surfaces and curves on the layer and switches its symmetry off
(else the copies' halves would be drawn over the originals).
Single objects (Mirror Display, Wheel Instances): symmdisp.py, in the same collection and with the same Suspend.
"""
import bpy
from bpy.props import BoolProperty, EnumProperty

SYMM_KEY = "sc_symm"                  # collection: its plane
OF_KEY = "sc_symm_of"                 # the half's empty: its collection's name
HOLDER = "Surfcore Symmetry"
PLANES = [("X", "YZ plane (X = 0)", ""), ("Y", "XZ plane (Y = 0)", ""), ("Z", "XY plane (Z = 0)", "")]


def layer_of_context(context):
    """The layer the commands work on: the Outliner's active collection, else the active object's layer."""
    from .picking import layer_of
    coll = None
    if context.area is not None and context.area.type == 'OUTLINER':
        coll = context.collection
    if coll is None and context.active_object is not None:
        coll = layer_of(context.active_object)
    if coll is None:
        coll = context.collection
    return coll


def holder_of(scene):
    """The scene's collection of symmetry pictures (the layers' halves, symmdisp.py's pictures), or None."""
    return next((c for c in scene.collection.children if c.name.startswith(HOLDER)), None)


def make_holder(scene):
    """holder_of, made when missing: one per scene, so that no scene shows another one's pictures."""
    h = holder_of(scene)
    if h is None:
        h = bpy.data.collections.get(HOLDER)
        if h is None or any(h.name in s.collection.children for s in bpy.data.scenes):
            h = bpy.data.collections.new(HOLDER)
        scene.collection.children.link(h)
    return h


def half_of(coll):
    for o in bpy.data.objects:
        if o.get(OF_KEY) == coll.name and o.instance_collection is coll:
            return o
    return None


def _scale(plane):
    s = [1.0, 1.0, 1.0]
    s["XYZ".index(plane)] = -1.0
    return s


def symmetry_on(scene, coll, plane=None):
    """Show the layer's symmetrical half (keeps its plane, or `plane`)."""
    if coll is scene.collection:
        raise ValueError("the Scene Collection cannot be a symmetric layer: put the objects into a collection")
    if coll.name.startswith(HOLDER):
        raise ValueError("not on the Surfcore Symmetry collection")
    plane = plane or coll.get(SYMM_KEY) or "Y"
    coll[SYMM_KEY] = plane
    e = half_of(coll)
    if e is None:
        e = bpy.data.objects.new(coll.name + " symmetry", None)
        e.instance_type = 'COLLECTION'
        e.instance_collection = coll
        e[OF_KEY] = coll.name
        e.empty_display_size = 0.0
        make_holder(scene).objects.link(e)
    e.location = (0.0, 0.0, 0.0)
    e.rotation_euler = (0.0, 0.0, 0.0)
    e.scale = _scale(plane)
    e.hide_select = True
    e.hide_viewport = bool(getattr(scene, "surfcore_symm_suspend", False))
    return e


def symmetry_off(coll):
    if SYMM_KEY in coll:
        del coll[SYMM_KEY]
    e = half_of(coll)
    if e is not None:
        bpy.data.objects.remove(e)


def is_symmetric(coll):
    return coll is not None and SYMM_KEY in coll


def create_geometry(context, coll):
    """Real mirrored objects for the layer's surfaces and curves; the layer's symmetry goes off. Returns the
    objects made and the number skipped (other kinds)."""
    from . import is_surface
    from .curves import curve_tuple, is_sc_curve
    from .curveedit import new_curve
    from .importing import TRIM_KEY
    from .surfedit import mirror_surface, new_surface, sworld
    import json
    plane = coll.get(SYMM_KEY, "Y")
    k = "XYZ".index(plane)
    made, skipped = [], 0
    for o in list(coll.all_objects):
        if o.get("sc_display") or o.get(OF_KEY):
            continue
        if is_surface(o):
            loops = json.loads(o[TRIM_KEY])["loops"] if TRIM_KEY in o else None
            S, loops = mirror_surface(sworld(o), plane, loops)
            made.append(new_surface(context, o.name + "_symmetric", S, o, loops))   # Alias 2027.1's name
        elif is_sc_curve(o):
            deg, knots, pts, w = curve_tuple(o, world=True)
            pts = [tuple(-c if i == k else c for i, c in enumerate(p)) for p in pts]
            made.append(new_curve(context, o.name + "_symmetric", (deg, knots, pts, w), o))
        else:
            skipped += 1
    symmetry_off(coll)
    return made, skipped


def on_suspend(self, context):
    for o in bpy.data.objects:
        if o.get(OF_KEY):
            o.hide_viewport = bool(context.scene.surfcore_symm_suspend)
    from .symmdisp import sync
    sync(context.scene, context.view_layer)         # the pictures of hidden originals stay hidden


class SURFCORE_OT_layer_symmetry(bpy.types.Operator):
    """Layer Symmetry On / Off (Alias: Layers > Symmetry): the automatic display of the symmetrical halves of the
    layer's objects (the layer: the Outliner's collection, else the active object's)"""
    bl_idname = "surfcore.layer_symmetry"
    bl_label = "Layer Symmetry"
    bl_options = {'REGISTER', 'UNDO'}
    on: BoolProperty(name="On", default=True)

    def execute(self, context):
        coll = layer_of_context(context)
        if coll is None:
            self.report({'INFO'}, "Layer Symmetry: pick an object of the layer, or a collection in the Outliner")
            return {'CANCELLED'}
        if self.on:
            try:
                symmetry_on(context.scene, coll)
            except ValueError as e:
                self.report({'WARNING'}, f"Layer Symmetry: {e}")
                return {'CANCELLED'}
            self.report({'INFO'}, f"Layer Symmetry on: {coll.name}, across the {coll[SYMM_KEY]} = 0 plane")
        else:
            symmetry_off(coll)
            self.report({'INFO'}, f"Layer Symmetry off: {coll.name}")
        return {'FINISHED'}


class SURFCORE_OT_layer_symmetry_plane(bpy.types.Operator):
    """Set Symmetry Plane (Alias: Layers > Symmetry): the plane across which the layer's symmetrical halves are
    displayed"""
    bl_idname = "surfcore.layer_symmetry_plane"
    bl_label = "Set Symmetry Plane"
    bl_options = {'REGISTER', 'UNDO'}
    plane: EnumProperty(name="Plane", items=PLANES, default="Y")

    def invoke(self, context, event):
        coll = layer_of_context(context)
        if coll is not None and SYMM_KEY in coll and not self.properties.is_property_set("plane"):
            self.plane = coll[SYMM_KEY]
        return self.execute(context)

    def execute(self, context):
        coll = layer_of_context(context)
        if coll is None:
            return {'CANCELLED'}
        try:
            symmetry_on(context.scene, coll, self.plane)
        except ValueError as e:
            self.report({'WARNING'}, f"Set Symmetry Plane: {e}")
            return {'CANCELLED'}
        return {'FINISHED'}


class SURFCORE_OT_layer_symmetry_create(bpy.types.Operator):
    """Create Symmetric Geometry (Alias: Layers > Symmetry): real objects from the layer's displayed symmetrical
    halves (surfaces with their trims, curves); the layer's symmetry goes off"""
    bl_idname = "surfcore.layer_symmetry_create"
    bl_label = "Create Symmetric Geometry"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        coll = layer_of_context(context)
        if not is_symmetric(coll):
            self.report({'INFO'}, "Create Symmetric Geometry: the layer has no symmetry (Layer Symmetry On first)")
            return {'CANCELLED'}
        made, skipped = create_geometry(context, coll)
        from .surfedit import _select
        _select(context, made)
        self.report({'INFO'}, f"Create Symmetric Geometry: {len(made)} object(s) on {coll.name}"
                              + (f", {skipped} other object(s) left" if skipped else "") + "; symmetry off")
        return {'FINISHED'}


def draw_box(layout, context):
    """The Layer Symmetry box (palette Object Edit)."""
    sc_ = context.scene
    coll = layer_of_context(context)
    box = layout.box()
    col = box.column(align=True)
    col.label(text=f"Layer Symmetry: {coll.name if coll else '-'}"
                   + (f" ({coll[SYMM_KEY]} = 0)" if is_symmetric(coll) else ""))
    row = col.row(align=True)
    row.operator("surfcore.layer_symmetry", text="On").on = True
    row.operator("surfcore.layer_symmetry", text="Off").on = False
    row = col.row(align=True)
    row.operator_menu_enum("surfcore.layer_symmetry_plane", "plane", text="Set Symmetry Plane")
    col.operator("surfcore.layer_symmetry_create")
    col.prop(sc_, "surfcore_symm_suspend")


class SURFCORE_MT_layer_symmetry(bpy.types.Menu):
    bl_label = "Symmetry"
    bl_idname = "SURFCORE_MT_layer_symmetry"

    def draw(self, context):
        lay = self.layout
        lay.operator("surfcore.layer_symmetry", text="On").on = True
        lay.operator("surfcore.layer_symmetry", text="Off").on = False
        lay.operator_menu_enum("surfcore.layer_symmetry_plane", "plane", text="Set Symmetry Plane")
        lay.operator("surfcore.layer_symmetry_create")
        lay.separator()
        lay.prop(context.scene, "surfcore_symm_suspend")


CLASSES = (SURFCORE_OT_layer_symmetry, SURFCORE_OT_layer_symmetry_plane, SURFCORE_OT_layer_symmetry_create,
           SURFCORE_MT_layer_symmetry)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.surfcore_symm_suspend = BoolProperty(
        name="Suspend Symmetry Display", default=False, update=on_suspend,
        description="Alias: temporarily suspends the display of layer symmetry (Mirror Display and Wheel Instances "
                    "too)")


def unregister():
    if hasattr(bpy.types.Scene, "surfcore_symm_suspend"):
        del bpy.types.Scene.surfcore_symm_suspend
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
