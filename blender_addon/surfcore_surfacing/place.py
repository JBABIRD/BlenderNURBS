# SPDX-License-Identifier: GPL-3.0-or-later
"""Place (Alias Transform palette): move and turn the picked objects so that points on them go to target points.

    pick the objects to place, choose Place
    click 1 to 3 source points (Ctrl: point snap, Ctrl+Alt: curve snap, Alt: grid), Enter
    click as many target points: the objects move when the last one is clicked
        1 pair:  move only
        2 pairs: move, and turn so that the line between the points takes the target line's direction
        3 pairs: Alias' From / To Origin, Vector, Plane: the first point goes onto the first target, the
                 direction to the second onto the direction to the second target, the plane of the three onto
                 the plane of the three targets (no scaling)
    Options as Alias' Place Tool Control: Keep original (off: the object itself moves; on: a copy is placed),
    Set Local Axis of From Object (on: with three pairs, the placed object's local axes become the target frame).
    Esc: start again
"""
import json

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatVectorProperty, IntProperty, StringProperty
from mathutils import Matrix

STATE = "surfcore_place"           # scene: {"src": [...], "dst": [...], "phase": "src" | "dst", "objects": [...]}


def frame(P):
    """Alias' placement frame of origin, vector and plane points: X toward the vector point, Z normal to the plane
    of the three, Y = Z x X (columns). None when the points are collinear."""
    o, v, w = (np.asarray(q, dtype=np.float64) for q in P[:3])
    x = v - o
    if np.linalg.norm(x) < 1e-15:
        return None
    x = x / np.linalg.norm(x)
    z = np.cross(x, w - o)
    if np.linalg.norm(z) < 1e-12 * max(1.0, np.linalg.norm(w - o)):
        return None
    z = z / np.linalg.norm(z)
    return np.column_stack([x, np.cross(z, x), z])


def rigid(src, dst):
    """4x4 rigid transform taking the source points to the targets (see the module doc)."""
    S, D = np.asarray(src, dtype=np.float64), np.asarray(dst, dtype=np.float64)
    R = np.eye(3)
    if len(S) == 2:
        a, b = S[1] - S[0], D[1] - D[0]
        if np.linalg.norm(a) > 1e-15 and np.linalg.norm(b) > 1e-15:
            a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
            v = np.cross(a, b)
            s, c = np.linalg.norm(v), float(np.dot(a, b))
            if s < 1e-12:
                if c < 0:                                   # opposite: half turn about any perpendicular
                    ax = np.cross(a, [1.0, 0, 0])
                    if np.linalg.norm(ax) < 1e-6:
                        ax = np.cross(a, [0, 1.0, 0])
                    ax /= np.linalg.norm(ax)
                    R = 2 * np.outer(ax, ax) - np.eye(3)
            else:
                K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]]) / s
                ang = np.arctan2(s, c)
                R = np.eye(3) + np.sin(ang) * K + (1 - np.cos(ang)) * (K @ K)
    elif len(S) >= 3:
        Fs, Fd = frame(S[:3]), frame(D[:3])
        if Fs is not None and Fd is not None:
            R = Fd @ Fs.T
        else:                                               # collinear points: the line pair as above
            return rigid(S[:2], D[:2])
    cs, cd = S[0], D[0]
    M = np.eye(4)
    M[:3, :3] = R
    M[:3, 3] = cd - R @ cs
    return M


def set_axes(ob, R):
    """The object's local axes become R (3x3, columns); the pivot and the geometry stay."""
    from . import is_surface
    from .curves import is_sc_curve
    new = R.to_4x4()
    new.translation = ob.matrix_world.translation.copy()
    if is_sc_curve(ob):
        from .curveedit import replace_curve, world
        crv = world(ob)
        ob.matrix_world = new
        replace_curve(ob, crv)
    elif is_surface(ob):
        from .surfedit import replace_surface, sworld
        S = sworld(ob)
        ob.matrix_world = new
        replace_surface(ob, S)


def _state(scene):
    try:
        return json.loads(scene.get(STATE, "") or "{}")
    except ValueError:
        return {}


class SURFCORE_OT_place_click(bpy.types.Operator):
    """Place: click the source points, Enter, then the target points"""
    bl_idname = "surfcore.place_click"
    bl_label = "Place"
    bl_options = {'REGISTER', 'UNDO'}

    keep_original: BoolProperty(name="Keep original", default=False,
                                description="Place a copy; the object stays where it is (Alias' Keep original)")
    set_local_axis: BoolProperty(name="Set Local Axis of From Object", default=True,
                                 description="With three point pairs, the placed object's local axes become the "
                                             "target frame (Origin, Vector, Plane); the geometry stays")
    # Alias' Place Tool Control fields: the clicked points, editable afterwards in the options window
    pairs: IntProperty(default=0, options={'HIDDEN', 'SKIP_SAVE'})
    objects: StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})
    from_origin: FloatVectorProperty(name="From Origin", size=3, subtype='TRANSLATION', unit='LENGTH',
                                     options={'SKIP_SAVE'})
    from_vector: FloatVectorProperty(name="From Vector", size=3, subtype='TRANSLATION', unit='LENGTH',
                                     options={'SKIP_SAVE'})
    from_plane: FloatVectorProperty(name="From Plane", size=3, subtype='TRANSLATION', unit='LENGTH',
                                    options={'SKIP_SAVE'})
    to_origin: FloatVectorProperty(name="To Origin", size=3, subtype='TRANSLATION', unit='LENGTH',
                                   options={'SKIP_SAVE'})
    to_vector: FloatVectorProperty(name="To Vector", size=3, subtype='TRANSLATION', unit='LENGTH',
                                   options={'SKIP_SAVE'})
    to_plane: FloatVectorProperty(name="To Plane", size=3, subtype='TRANSLATION', unit='LENGTH',
                                  options={'SKIP_SAVE'})

    FROM = ("from_origin", "from_vector", "from_plane")
    TO = ("to_origin", "to_vector", "to_plane")

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "keep_original")
        lay.prop(self, "set_local_axis")
        for names in (self.FROM, self.TO):
            col = lay.column(align=True)
            for n in names[:max(self.pairs, 0)]:
                col.prop(self, n)

    def execute(self, context):
        """Place the objects with the point pairs in the From / To fields (the clicks fill them; the options
        window changes them, as Alias' typed fields)."""
        n = max(0, min(3, self.pairs))
        names = json.loads(self.objects) if self.objects else []
        if n == 0 or not names:
            self.report({'INFO'}, "Place: click the source and target points with the Place tool")
            return {'CANCELLED'}
        src = [list(getattr(self, f)) for f in self.FROM[:n]]
        dst = [list(getattr(self, f)) for f in self.TO[:n]]
        context.view_layer.update()
        M = Matrix(rigid(src, dst).tolist())
        Fd = frame(dst) if n >= 3 else None
        moved = 0
        for nm in names:
            o = bpy.data.objects.get(nm)
            if o is None or (o.parent is not None and o.parent.name in names):
                continue
            if self.keep_original:
                from .arrays import duplicate
                o = duplicate(o)
            o.matrix_world = M @ o.matrix_world
            if self.set_local_axis and Fd is not None:
                set_axes(o, Matrix(Fd.tolist()))
            moved += 1
        self.report({'INFO'}, f"Place: {moved} object(s) placed with {n} point pair(s)")
        return {'FINISHED'}

    def invoke(self, context, event):
        from .curves import snap
        if context.area is None or context.area.type != 'VIEW_3D':
            return {'PASS_THROUGH'}
        st = _state(context.scene)
        if not st.get("objects"):
            obs = [o.name for o in context.selected_objects if not o.get("sc_display")]
            if not obs:
                self.report({'INFO'}, "Place: pick the objects to place first")
                return {'CANCELLED'}
            st = {"objects": obs, "src": [], "dst": [], "phase": "src"}
        p, _what = snap(context, context.region, context.region_data, (event.mouse_region_x, event.mouse_region_y),
                        event.alt, event.ctrl, exclude=set(), spacing=context.scene.surfcore_curve.grid_spacing)
        if st["phase"] == "src":
            if len(st["src"]) < 3:
                st["src"].append(list(p))
            context.scene[STATE] = json.dumps(st)
            self.report({'INFO'}, f"Place: source point {len(st['src'])}" + ("; Enter: the targets" if st["src"] else ""))
            return {'FINISHED'}
        st["dst"].append(list(p))
        if len(st["dst"]) < len(st["src"]):
            context.scene[STATE] = json.dumps(st)
            self.report({'INFO'}, f"Place: target point {len(st['dst'])} of {len(st['src'])}")
            return {'FINISHED'}
        self.pairs = len(st["src"])
        self.objects = json.dumps(st["objects"])
        for f, p in zip(self.FROM, st["src"]):
            setattr(self, f, p)
        for f, p in zip(self.TO, st["dst"]):
            setattr(self, f, p)
        context.scene[STATE] = ""
        return self.execute(context)


class SURFCORE_OT_place_key(bpy.types.Operator):
    """Place keys: Enter (sources done / start again), Esc (start again)"""
    bl_idname = "surfcore.place_key"
    bl_label = "Place Key"
    bl_options = {'REGISTER'}
    action: EnumProperty(items=[("NEXT", "Next", ""), ("RESET", "Reset", "")], default="NEXT")

    def execute(self, context):
        st = _state(context.scene)
        if self.action == "RESET" or not st.get("src"):
            context.scene[STATE] = ""
            return {'FINISHED'} if self.action == "RESET" else {'CANCELLED', 'PASS_THROUGH'}         # (Enter: Repeat Last Tool)
        st["phase"] = "dst"
        context.scene[STATE] = json.dumps(st)
        self.report({'INFO'}, f"Place: now click {len(st['src'])} target point(s)")
        return {'FINISHED'}


class SURFCORE_TL_place(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "surfcore.place_tool"
    bl_label = "Place"
    bl_description = ("Pick objects, then click 1-3 source points, Enter, and the target points: the objects move "
                      "(and turn) onto them. Ctrl: point snap, Ctrl+Alt: curve snap")
    bl_icon = "ops.transform.translate"
    bl_widget = None
    bl_keymap = tuple(
        [("surfcore.place_click", {"type": 'LEFTMOUSE', "value": 'PRESS', **m}, None)
         for m in ({}, {"alt": True}, {"ctrl": True}, {"ctrl": True, "alt": True})]
        + [("surfcore.place_key", {"type": 'RET', "value": 'PRESS'}, {"properties": [("action", 'NEXT')]}),
           ("surfcore.place_key", {"type": 'ESC', "value": 'PRESS'}, {"properties": [("action", 'RESET')]}),
           ("surfcore.noop", {"type": 'MIDDLEMOUSE', "value": 'PRESS'}, None),
           ("surfcore.noop", {"type": 'RIGHTMOUSE', "value": 'PRESS'}, None)])


def prompt(context):
    st = _state(context.scene)
    if not st.get("objects"):
        return "Place: pick the objects first (Pick tool), then click the source points here"
    if st.get("phase") == "dst":
        return f"Place: click target point {len(st['dst']) + 1} of {len(st['src'])}   Esc: start again"
    return (f"Place: click source point {len(st['src']) + 1} (1 to 3)   Enter: the targets   Esc: start again   "
            "Ctrl: point  Ctrl+Alt: curve")


CLASSES = (SURFCORE_OT_place_click, SURFCORE_OT_place_key)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.utils.register_tool(SURFCORE_TL_place, separator=False, group=False)


def unregister():
    try:
        bpy.utils.unregister_tool(SURFCORE_TL_place)
    except (RuntimeError, ValueError):
        pass
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
