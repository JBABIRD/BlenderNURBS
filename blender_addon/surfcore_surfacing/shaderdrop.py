# SPDX-License-Identifier: GPL-3.0-or-later
"""Shaders dragged into the view, and Apply Shaders.

Drag (from a swatch of the Shader Library's panel, or of the shelf): let go over a picked surface, all picked ones get the shader; over one that
is not picked, only that one, and the pick stays; over nothing, nothing. Esc or a right click ends it. Meanwhile the swatch hangs at the mouse,
the surfaces that would get the shader are outlined and the status bar counts them. (Alias' help: "drag a shader onto selected objects".)
A press and release on a swatch of the panel without moving is a click: the picked surfaces get the shader.

Apply Shaders as Alias 2027.1 (alias_check/SHADERS_2027.md): the tool begins with nothing picked; a click on geometry, or a box round it, gives
it the current shader and leaves nothing picked. Middle button: radial menu Assign By Component, Material, Object, Layer. Right button: radial
menu Make Material Active, Shader Edit Tool, New From Current; the next click does it. Another tool ends it; Esc too (in Alias Esc does nothing)."""
import bpy
import numpy as np
from bpy.props import EnumProperty, StringProperty
from mathutils import Vector

from . import prompts
from . import viewmath as view3d_utils
from .shaderassets import LIBRARY_TYPES

MARK = (0.25, 0.85, 1.0, 1.0)
MOST = 600                  # so many surfaces are outlined; the status bar counts all
_state = {"handles": [], "key": "", "mouse": None, "region": None, "names": (), "lines": None, "box": None, "texture": {}, "holding": False}


# --------------------------------------------------------------------------- what lies under the mouse

def hit(context, view, mouse):
    """The object (a surface's CV object, a mesh) in front under the mouse that can take a shader, or None. Holes of trimmed surfaces
    are open, surfaces drawn by their border count with their whole face."""
    from .borders import scene_ray_cast
    from .picking import is_templated, on_reference_layer
    from .shaderlib import takes
    region, rv3d = view
    o = view3d_utils.region_2d_to_origin_3d(region, rv3d, mouse)
    d = view3d_utils.region_2d_to_vector_3d(region, rv3d, mouse)
    if o is None or d is None:
        return None
    o, d = Vector(o), Vector(d).normalized()
    dg = context.evaluated_depsgraph_get()
    for _n in range(30):
        ok, at, _nrm, _i, ob, _m = scene_ray_cast(context, dg, o, d)
        if not ok or ob is None:
            return None
        ob = ob.original
        if ob.get("sc_display") and ob.parent is not None:
            ob = ob.parent
        if takes(ob) and not is_templated(ob) and not on_reference_layer(ob):
            return ob
        o = Vector(at) + d * max(1e-6, 1e-5 * (Vector(at) - o).length)         # (a template, a reference: what is behind it)
    return None


def meant(ob, picks):
    """The names of the objects that a shader let go over `ob` goes to: all picked ones (names) when it is one of them, else it alone."""
    return [] if ob is None else picks if ob.name in picks else [ob.name]


# --------------------------------------------------------------------------- the picture at the mouse, the outlines

def _outline(obs):
    """World points of the lines round the objects."""
    from . import display_child, is_surface
    from .borders import _world_border
    out = []
    for ob in obs:
        if is_surface(ob):
            disp = display_child(ob)
            if disp is not None and disp.type == 'MESH':
                co, pairs = _world_border(ob, disp)
                if len(pairs):
                    out.append(co[np.asarray(pairs).ravel()])
                    continue
                ob = disp                       # (a closed surface has no border: its box)
        B = np.array([tuple(c) for c in ob.bound_box])
        M = np.array(ob.matrix_world)
        B = B @ M[:3, :3].T + M[:3, 3]
        out.append(B[[0, 1, 1, 2, 2, 3, 3, 0, 4, 5, 5, 6, 6, 7, 7, 4, 0, 4, 1, 5, 2, 6, 3, 7]])
    return np.concatenate(out).astype(np.float32) if out else None


def _mark(names):
    names = tuple(names)
    if names != _state["names"]:
        _state["names"], _state["lines"] = names, None
        if names:
            import gpu
            from gpu_extras.batch import batch_for_shader
            co = _outline([bpy.data.objects[n] for n in names[:MOST]])
            if co is not None and not bpy.app.background:
                _state["lines"] = batch_for_shader(gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR'), 'LINES', {"pos": co})


def _draw_lines():
    import gpu
    b, region = _state["lines"], bpy.context.region
    if b is None or region is None:
        return
    sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    sh.uniform_float("viewportSize", (region.width, region.height))
    sh.uniform_float("lineWidth", 3.0 * bpy.context.preferences.system.ui_scale)
    sh.uniform_float("color", MARK)
    gpu.state.blend_set('ALPHA')
    b.draw(sh)
    gpu.state.blend_set('NONE')


def _texture(idn):
    """The swatch's picture for drawing."""
    from .icons import pixels
    if idn not in _state["texture"]:
        import gpu
        tex = None
        got = pixels("shader " + idn)
        if got is not None:
            size, px = got
            tex = gpu.types.GPUTexture(size, format='RGBA16F', data=gpu.types.Buffer('FLOAT', len(px), px))
        _state["texture"][idn] = tex
    return _state["texture"][idn]


def _draw_swatch():
    import blf
    import gpu
    from gpu_extras.presets import draw_texture_2d

    from .shaderlib import name_of
    region = bpy.context.region
    if region is None or _state["region"] != region.as_pointer():
        return
    ui = bpy.context.preferences.system.ui_scale
    x, y = _state["mouse"]
    box = _state["box"]
    if box is not None:
        from gpu_extras.batch import batch_for_shader
        sh = gpu.shader.from_builtin('UNIFORM_COLOR')
        (x0, y0), (x1, y1) = box, (x, y)
        sh.uniform_float("color", MARK)
        batch_for_shader(sh, 'LINE_LOOP', {"pos": [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]}).draw(sh)
    key, size = _state["key"], 56 * ui
    from . import shadernodes as sn
    tex = _texture(key) if key in sn.BY_ID else None
    gpu.state.blend_set('ALPHA')
    x, y = x + 14 * ui, y - 14 * ui - size
    if tex is not None:
        draw_texture_2d(tex, (x, y), size, size)
    n = len(_state["names"])
    text = name_of(key) + (f": {n} surfaces" if n > 1 else "")
    blf.size(0, 12 * ui)
    blf.enable(0, blf.SHADOW)
    blf.shadow(0, 5, 0, 0, 0, 1)
    blf.color(0, 1, 1, 1, 1)
    blf.position(0, x + (0 if tex is None else 2 * ui), y - 14 * ui, 0)
    blf.draw(0, text)
    blf.disable(0, blf.SHADOW)
    gpu.state.blend_set('NONE')


def _show(on, key=""):
    for h in _state["handles"]:
        bpy.types.SpaceView3D.draw_handler_remove(h, 'WINDOW')
    _state.update(handles=[], key=key, mouse=None, region=None, names=(), lines=None, box=None, holding=False)
    if on:
        add = bpy.types.SpaceView3D.draw_handler_add
        _state["handles"] = [add(_draw_lines, (), 'WINDOW', 'POST_VIEW'), add(_draw_swatch, (), 'WINDOW', 'POST_PIXEL')]


def holding():
    """Is a shader being dragged?"""
    return _state["holding"]


class _InView:
    """What the two steps share: where the mouse is, what it is over, the end."""

    def _over(self, context, event):
        """The view under the mouse and the object there; None, None over anything else."""
        found = prompts.view_under_mouse(context, event)
        _state["region"] = None if found is None else found[0][0].as_pointer()
        if found is None:
            return None, None
        view, mouse = found
        _state["mouse"] = mouse
        return found, hit(context, view, mouse)

    def _end(self, context):
        _show(False)
        prompts.set_status(context, None)
        prompts._redraw_views(context)

    def _stop(self, context):                   # another tool was chosen
        _show(False)
        prompts._redraw_views(context)


class SURFCORE_OT_shader_drag(_InView, bpy.types.Operator):
    """Drag the shader onto a surface in the view: onto a picked one, all picked surfaces get it"""
    # The sidebar's button (a prop_enum: the only kind that acts on the press) goes on waiting for the release or a drag of its own; kept from
    # it, it would swallow the next press on a swatch. So the panel draws the swatches as labels while a shader is held (`holding`): the button
    # is gone then, and its waiting with it.
    bl_idname = "surfcore.shader_drag"
    bl_label = "Assign Shader"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    shader: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    asset_library_type: EnumProperty(items=LIBRARY_TYPES, options={'HIDDEN', 'SKIP_SAVE'})
    asset_library_identifier: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    relative_asset_identifier: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        from .shaderassets import of_asset
        from .shaderlib import picked
        self._shelf = bool(self.relative_asset_identifier)
        self._key = of_asset(self.relative_asset_identifier) if self._shelf else self.shader
        if not self._key or _state["handles"]:
            return {'CANCELLED'}
        self._from, self._moved, self._obs = (event.mouse_x, event.mouse_y), self._shelf, []
        self._picks = [o.name for o in picked(context)]
        _show(True, self._key)
        _state["holding"] = True
        prompts._redraw_views(context)
        prompts.running(self, self._stop)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        """From a script: onto the picked objects."""
        from .shaderlib import give
        return give(self, context, self.shader)

    def _look(self, context, event):
        """Note what the shader would go to if it were let go here."""
        from .shaderlib import name_of
        _found, ob = self._over(context, event)
        self._obs = meant(ob, self._picks)
        _mark(self._obs)
        name, n = name_of(self._key), len(self._obs)
        if not n:
            text = f"{name}: let go over a surface.   Esc: cancel"
        elif self._obs is not self._picks:
            text = f"{name}: {ob.name}.   Esc: cancel"
        else:
            text = f"{name}: {n} picked surfaces.   Esc: cancel"
        prompts.set_status(context, text)
        prompts._redraw_views(context)

    def modal(self, context, event):
        from .shaderlib import give
        if prompts.stopped(self):
            return {'CANCELLED'}
        if event.type in {'ESC', 'RIGHTMOUSE', 'WINDOW_DEACTIVATE'}:
            self._end(context)
            return {'CANCELLED'}
        if event.type == 'LEFTMOUSE' and event.value != 'RELEASE':          # (the button is down: a second press means its release was lost)
            self._end(context)
            return {'CANCELLED', 'PASS_THROUGH'}
        if event.type == 'MOUSEMOVE':
            self._moved = self._moved or max(abs(event.mouse_x - self._from[0]), abs(event.mouse_y - self._from[1])) \
                > 6 * context.preferences.system.ui_scale
            if self._moved:
                self._look(context, event)
        elif event.type == 'LEFTMOUSE':
            if self._moved:
                self._look(context, event)
                obs = [bpy.data.objects[n] for n in self._obs]
                self._end(context)
                return give(self, context, self._key, obs) if obs else {'CANCELLED'}
            self._end(context)                                              # a click (so quick, perhaps, that the button is still there)
            done = give(self, context, self._key)
            return done if self._shelf else done | {'PASS_THROUGH'}
        return {'RUNNING_MODAL'}

    def cancel(self, context):
        self._end(context)


BY = [("COMPONENT", "Component", "The surface or mesh that is clicked (Alias' default)"),
      ("MATERIAL", "Material", "Everything that has the same shader as the clicked one"),
      ("OBJECT", "Object", "Everything in the clicked one's group"),
      ("LAYER", "Layer", "Everything on the clicked one's layer")]


def reached(context, obs, by):
    """The objects that a click on `obs` reaches in Apply Shaders' mode `by`."""
    from .picking import object_group, same_set
    from .shaderlib import targets
    out = {}
    for ob in obs:
        if ob.name in out:
            continue
        if by == "OBJECT":
            g = object_group(ob)
            more = targets([g]) if g is not None else [ob]
        elif by == "COMPONENT":
            more = [ob]
        else:
            more = targets(same_set(context, ob, "SHADER" if by == "MATERIAL" else "LAYER"))
        out.update((o.name, o) for o in more)
    return list(out.values())


# Apply Shaders' steps (Alias' prompts): what a click does; chosen on the right button's radial menu
STEPS = {"ASSIGN": "Click on the geometry that you wish to assign the shader to",
         "ACTIVE": "Click on geometry to make its shader active",
         "EDIT": "Click on geometry to open its shader in the Shader Editor",
         "COPY": "Click on geometry to duplicate its shader"}
_apply = {"step": "ASSIGN"}


class SURFCORE_OT_apply_mode(bpy.types.Operator):
    """What a click of Apply Shaders does, and what it reaches"""
    bl_idname = "surfcore.apply_mode"
    bl_label = "Apply Shaders"
    bl_options = {'INTERNAL'}

    step: EnumProperty(items=[(k, k.title(), v) for k, v in STEPS.items()], options={'SKIP_SAVE'})
    by: EnumProperty(items=[("KEEP", "Keep", "")] + BY, default="KEEP", options={'SKIP_SAVE'})

    @classmethod
    def description(cls, _context, props):
        return STEPS[props.step] if props.by == "KEEP" else next(t for k, _n, t in BY if k == props.by)

    def execute(self, context):
        _apply["step"] = self.step
        if self.by != "KEEP":
            context.window_manager.surfcore_shader_by = self.by
        return {'FINISHED'}


def _radial(layout, entries):
    """Entries {side: (text, icon, properties)} in Blender's order of a pie: left, right, down, up."""
    pie = layout.menu_pie()
    for side in ("left", "right", "down", "up"):
        if side in entries:
            text, ic, props = entries[side]
            op = pie.operator("surfcore.apply_mode", text=text, icon=ic)
            for k, v in props.items():
                setattr(op, k, v)
        else:
            pie.separator()


class SURFCORE_MT_apply_by(bpy.types.Menu):
    """Middle button: what a click reaches"""
    bl_label = "Assign By"

    def draw(self, context):
        now = context.window_manager.surfcore_shader_by
        name = dict((k, n) for k, n, _t in BY)
        _radial(self.layout, {side: ("Assign By " + name[k], 'CHECKMARK' if k == now else 'NONE', {"step": "ASSIGN", "by": k})
                              for side, k in (("up", "COMPONENT"), ("right", "MATERIAL"), ("down", "OBJECT"), ("left", "LAYER"))})


class SURFCORE_MT_apply_tools(bpy.types.Menu):
    """Right button: what a click does"""
    bl_label = "Apply Shaders"

    def draw(self, _context):
        _radial(self.layout, {"up": ("Make Material Active", 'EYEDROPPER', {"step": "ACTIVE"}),
                              "right": ("Shader Edit Tool", 'NODE_MATERIAL', {"step": "EDIT"}),
                              "down": ("New From Current", 'DUPLICATE', {"step": "COPY"})})


class SURFCORE_OT_apply_shaders(_InView, bpy.types.Operator):
    """Apply Shaders: click surfaces, or drag a box round them, to give them the current shader. Middle button: what a click reaches; right button: tools"""
    bl_idname = "surfcore.apply_shaders"
    bl_label = "Apply Shaders"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        if context.area is None or context.mode != 'OBJECT':
            self.report({'INFO'}, "Apply Shaders: in Object Mode in a 3D view")
            return {'CANCELLED'}
        from .shaderlib import pick_only
        self._press = None
        _apply["step"] = "ASSIGN"
        if context.selected_objects:                                # (as Alias: the tool begins with nothing picked)
            with prompts.internal():
                pick_only(context, [])
                bpy.ops.ed.undo_push(message="Apply Shaders")
        _show(True, "")
        prompts.running(self, self._stop)
        context.window_manager.modal_handler_add(self)
        self._say(context)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        """From a script: the current shader onto what is picked."""
        from .shaderlib import current, give
        return give(self, context, current(context.scene))

    def _say(self, context):
        from .shaderlib import current, name_of
        _state["key"] = key = current(context.scene)
        step = _apply["step"]
        by = f", or drag a box (by {context.window_manager.surfcore_shader_by.title()})" if step == "ASSIGN" else ""
        prompts.set_status(context, f"Apply Shaders: {name_of(key)}.   ► {STEPS[step]}{by}   Middle button: assign by ...   Right button: tools   "
                                    "Esc: end")

    def _give(self, context, obs):
        """A click or box as Alias: it picks or un-picks, and all that is picked then gets the shader (picked meanwhile in the Outliner, say);
        nothing stays picked."""
        from .shaderlib import current, give, pick_only, picked
        was = picked(context)
        obs = [o for o in was if o not in obs] + [o for o in obs if o not in was]
        obs = reached(context, obs, context.window_manager.surfcore_shader_by)
        if obs:
            with prompts.internal():
                give(self, context, current(context.scene), obs)
                pick_only(context, [])
                bpy.ops.ed.undo_push(message="Apply Shaders")

    def _tool(self, context, ob):
        """A click in one of the right button's three steps."""
        from .shaderlib import NONE, copy_of, key_of, name_of, shader_on
        if ob is None:
            return
        step, m, scene = _apply["step"], shader_on(ob), context.scene
        if step == "ACTIVE":
            scene.surfcore_shader = NONE if m is None else key_of(m)
            _apply["step"] = "ASSIGN"
            self.report({'INFO'}, f"{name_of(scene.surfcore_shader)} is the current shader")
            with prompts.internal():
                bpy.ops.ed.undo_push(message="Make Material Active")        # (else undoing the next click would take the old shader back)
            return
        if m is None:
            self.report({'INFO'}, f"{ob.name} has the default shader")
            return
        with prompts.internal():
            if step == "COPY":
                m = copy_of(m)
                scene.surfcore_shader = "=" + m.name
                self.report({'INFO'}, f"{m.name}: a copy, now the current shader")
                bpy.ops.ed.undo_push(message="Duplicate Shader")
            elif scene.surfcore_shader != key_of(m):                # (as Alias: the shader in the editor is the active one)
                scene.surfcore_shader = key_of(m)
                bpy.ops.ed.undo_push(message="Shader Edit Tool")
            bpy.ops.surfcore.shader_editor(material=m.name)

    def modal(self, context, event):
        if prompts.stopped(self):
            return {'CANCELLED'}
        if event.type == 'ESC' and event.value == 'PRESS':
            self._end(context)
            return {'CANCELLED'}
        if event.shift or event.alt:                                # (tumble, track, dolly, marking menus)
            return {'PASS_THROUGH'}
        if event.type == 'MOUSEMOVE':
            if self._press is None:
                _f, ob = self._over(context, event)
                by = context.window_manager.surfcore_shader_by if _apply["step"] == "ASSIGN" else "COMPONENT"
                _mark(o.name for o in (reached(context, [ob], by) if ob is not None else []))
            else:
                region = self._press[0][0]
                _state["mouse"] = (event.mouse_x - region.x, event.mouse_y - region.y)
                a, b = self._press[1], _state["mouse"]
                _state["box"] = a if _apply["step"] == "ASSIGN" and max(abs(a[0] - b[0]), abs(a[1] - b[1])) > 6 else None
            self._say(context)
            prompts._redraw_views(context)
            return {'PASS_THROUGH'} if self._press is None else {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE' and event.value in {'PRESS', 'DOUBLE_CLICK'}:
            found, _ob = self._over(context, event)
            if found is None:
                return {'PASS_THROUGH'}
            self._press = found
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE' and self._press is not None:
            view, a = self._press
            b = (event.mouse_x - view[0].x, event.mouse_y - view[0].y)
            self._press = _state["box"] = None
            if _apply["step"] != "ASSIGN":
                self._tool(context, hit(context, view, a))
            elif max(abs(a[0] - b[0]), abs(a[1] - b[1])) > 6:
                self._give(context, boxed(context, view, a, b))
            else:
                ob = hit(context, view, a)
                self._give(context, [ob] if ob is not None else [])
            self._say(context)
            return {'RUNNING_MODAL'}
        if event.type in {'MIDDLEMOUSE', 'RIGHTMOUSE'} and event.value == 'PRESS' and not event.ctrl:
            if self._over(context, event)[0] is None:
                return {'PASS_THROUGH'}
            with prompts.internal():
                bpy.ops.wm.call_menu_pie(name="SURFCORE_MT_apply_by" if event.type == 'MIDDLEMOUSE' else "SURFCORE_MT_apply_tools")
            return {'RUNNING_MODAL'}
        return {'PASS_THROUGH'}

    def cancel(self, context):
        self._end(context)


def boxed(context, view, a, b):
    """The objects that take a shader and lie in or cross the box a b (region pixels), as a box pick: hidden ones behind others too."""
    from . import display_child, is_surface
    from .borders import _to_screen
    from .nametable import objects_by_name
    from .picking import is_templated, on_reference_layer
    from .shaderlib import takes
    region, rv3d = view
    x0, x1 = sorted((a[0], b[0]))
    y0, y1 = sorted((a[1], b[1]))
    out = []
    with objects_by_name():
        for ob in context.visible_objects:
            if not takes(ob) or is_templated(ob) or on_reference_layer(ob):
                continue
            d = display_child(ob) if is_surface(ob) else ob
            if d is None or d.type != 'MESH' or not len(d.data.vertices):
                continue
            box = _to_screen(region, rv3d, d.matrix_world, np.array([tuple(c) for c in d.bound_box]))
            if np.isfinite(box).all() and (box[:, 0].max() < x0 or box[:, 0].min() > x1 or box[:, 1].max() < y0 or box[:, 1].min() > y1):
                continue
            co = np.empty(3 * len(d.data.vertices), np.float32)
            d.data.vertices.foreach_get("co", co)
            p = _to_screen(region, rv3d, d.matrix_world, co.reshape(-1, 3))
            with np.errstate(invalid='ignore'):
                inside = ((p[:, 0] >= x0) & (p[:, 0] <= x1) & (p[:, 1] >= y0) & (p[:, 1] <= y1)).any()
            if inside or hit(context, view, ((x0 + x1) / 2, (y0 + y1) / 2)) == ob:
                out.append(ob)
    return out


CLASSES = (SURFCORE_OT_shader_drag, SURFCORE_OT_apply_mode, SURFCORE_MT_apply_by, SURFCORE_MT_apply_tools, SURFCORE_OT_apply_shaders)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.WindowManager.surfcore_shader_by = EnumProperty(name="Assign By", items=BY, description="What a click of Apply Shaders reaches")


def unregister():
    _show(False)
    _state["texture"].clear()
    if hasattr(bpy.types.WindowManager, "surfcore_shader_by"):
        del bpy.types.WindowManager.surfcore_shader_by
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
