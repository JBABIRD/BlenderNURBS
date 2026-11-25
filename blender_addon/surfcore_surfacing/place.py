# SPDX-License-Identifier: GPL-3.0-or-later
"""Place (Alias Transform palette): move and turn the picked objects so that points on them go to target points.

    pick the objects to place, choose Place
    click 1 to 3 source points (Ctrl: point snap, Ctrl+Alt: curve snap, Alt: grid), Enter
    click as many target points: the objects move when the last one is clicked
        1 pair:  move only
        2 pairs: move, and turn so that the line between the points takes the target line's direction
        3 pairs: move and turn so that the three points fit the three targets best (no scaling)
    Esc: start again
"""
import json

import bpy
import numpy as np
from bpy.props import EnumProperty
from mathutils import Matrix

STATE = "surfcore_place"           # scene: {"src": [...], "dst": [...], "phase": "src" | "dst", "objects": [...]}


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
        cs, cd = S.mean(axis=0), D.mean(axis=0)
        H = (S - cs).T @ (D - cd)
        U, _s, Vt = np.linalg.svd(H)
        dfix = np.sign(np.linalg.det(Vt.T @ U.T)) or 1.0
        R = Vt.T @ np.diag([1, 1, dfix]) @ U.T
    cs = S.mean(axis=0) if len(S) >= 3 else S[0]
    cd = D.mean(axis=0) if len(S) >= 3 else D[0]
    M = np.eye(4)
    M[:3, :3] = R
    M[:3, 3] = cd - R @ cs
    return M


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
        M = Matrix(rigid(st["src"], st["dst"]).tolist())
        moved = 0
        for n in st["objects"]:
            o = bpy.data.objects.get(n)
            if o is None or (o.parent is not None and o.parent.name in st["objects"]):
                continue
            o.matrix_world = M @ o.matrix_world
            moved += 1
        context.scene[STATE] = ""
        self.report({'INFO'}, f"Place: {moved} object(s) placed with {len(st['src'])} point pair(s)")
        return {'FINISHED'}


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
            return {'FINISHED'}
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
