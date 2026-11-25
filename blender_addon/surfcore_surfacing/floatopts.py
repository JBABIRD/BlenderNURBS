# SPDX-License-Identifier: GPL-3.0-or-later
"""Floating tool option windows, as in Alias.

The options of the last Surfcore tool are shown in a small window of their own that floats over
Blender's main window (a child window: it stays in front of it and can be moved anywhere, also to
another screen). Changing an option re-runs the tool, exactly like Blender's "Adjust Last Operation"
panel (undo, then the tool again with the new options); that panel is hidden in the 3D views while
the floating window shows a Surfcore tool. While Trim Surface runs, the window shows its Trim
Control.

The window is a Text Editor area in a child window (screen.area_dupli) with only its sidebar shown;
the panel below draws there. Closing the window hides it until the next tool; the palette's
Settings tab (Floating Tool Options) switches it off. On Windows the window is titled, sized and
placed with the Win32 API; the last place is remembered.
"""
import sys
import traceback

import bpy

TITLE = "Tool Options"
CATEGORY = "Tool Options"
TICK = 0.1

# interaction operators that never show (picking, view and mode switches)
SKIP = {"SURFCORE_OT_pick_click", "SURFCORE_OT_mouse", "SURFCORE_OT_pick_mode", "SURFCORE_OT_pick_nothing",
        "SURFCORE_OT_controls", "SURFCORE_OT_visibility", "SURFCORE_OT_toggle_template", "SURFCORE_OT_toggle_shade",
        "SURFCORE_OT_use_tool", "SURFCORE_OT_palette_tool", "SURFCORE_OT_alias_dispatch", "SURFCORE_OT_pick_visible",
        "SURFCORE_OT_grow_shrink", "SURFCORE_OT_float_options"}
HIDE_PROPS = {"rna_type", "sc_options_only", "sc_inputs"}

_st = {"win": None,          # as_pointer() of the floating window
       "shown": None,        # key of the tool shown
       "closed": None,       # key of the tool whose window the user closed
       "snap": None,         # (key, values) of the options as last run
       "hud": {},            # space pointer -> show_region_hud before we hid it
       "hwnd": None,
       "rect": None,
       "placed": False,
       "redo": False}


def prefs():
    try:
        return bpy.context.preferences.addons[__package__].preferences
    except (KeyError, AttributeError):
        return None


def enabled():
    p = prefs()
    return p is None or p.float_options


# ---------------------------------------------------------------------------- the operation shown

def _visible(op):
    return [p.identifier for p in op.properties.bl_rna.properties
            if p.identifier not in HIDE_PROPS and not p.is_hidden and p.type != 'POINTER']


def _redoable(op):
    o = op.bl_options
    return 'REGISTER' in o and 'UNDO' in o


def current(wm):
    """(tool operator or None, live): the last Surfcore tool with options, and whether it is still
    the last operation that can be redone (Blender's rule for "Adjust Last Operation")."""
    ops = list(wm.operators)
    last = next((o for o in reversed(ops) if _redoable(o)), None)
    for o in reversed(ops):
        if o.bl_idname.startswith("SURFCORE_OT_") and o.bl_idname not in SKIP and _redoable(o) and _visible(o):
            return o, o == last
    return None, False


def _key(op):
    return None if op is None else (op.bl_idname, op.as_pointer())


def _values(op):
    out = []
    for name in _visible(op):
        v = getattr(op.properties, name)
        if not isinstance(v, (str, int, float, bool)) and hasattr(v, "__len__"):
            v = tuple(v) if not isinstance(v, set) else tuple(sorted(v))
        out.append((name, v))
    return tuple(out)


def _trim_active():
    from . import trimtool
    return trimtool.ACTIVE.get("op") is not None


# ---------------------------------------------------------------------------- drawing

class _Layout:
    """A UILayout whose prop(op_proxy, ...) calls go to the operator's stored properties."""

    def __init__(self, lay, props):
        object.__setattr__(self, "_lay", lay)
        object.__setattr__(self, "_props", props)

    def __getattr__(self, name):
        attr = getattr(self._lay, name)
        if not callable(attr):
            return attr

        def call(*a, **k):
            a = tuple(self._props if isinstance(x, _Op) else x for x in a)
            r = attr(*a, **k)
            return _Layout(r, self._props) if isinstance(r, bpy.types.UILayout) else r
        return call

    def __setattr__(self, name, value):
        setattr(self._lay, name, value)


class _Op:
    """Stands in for the operator instance in its own draw(): self.layout, self.<option>."""

    def __init__(self, op, lay):
        object.__setattr__(self, "_op", op)
        object.__setattr__(self, "layout", _Layout(lay, op.properties))

    def __getattr__(self, name):
        try:
            return getattr(self._op.properties, name)
        except AttributeError:
            return getattr(self._op, name)


def _idname(op):
    mod, fn = op.split(".")
    return f"{mod.upper()}_OT_{fn}"


def _label_of(idname):
    """The palette name of a tool (for its icon)."""
    from . import palette
    for table in palette.ALL_TABLES:
        for e in table:
            if len(e) == 2 and isinstance(e[1], dict):
                ops = [v[0] for v in e[1].values()]
            elif len(e) == 3 and isinstance(e[1], str) and e[1] not in ("MENU", palette.TOOL):
                ops = [e[1]]
            else:
                continue
            if any(_idname(o) == idname for o in ops):
                return e[0]
    return None


def draw_options(layout, context):
    from . import trimtool
    from .icons import icon
    if trimtool.draw_control(layout, context):
        return
    op, live = current(context.window_manager)
    if op is None:
        layout.label(text="No tool options yet")
        return
    label = _label_of(op.bl_idname) or op.bl_label
    head = layout.row()
    head.label(text=op.bl_label, icon_value=icon(label))
    if not live:
        layout.label(text="Picked or changed since: options are fixed", icon='INFO')
    col = layout.column()
    col.enabled = live
    cls = bpy.types.Operator.bl_rna_get_subclass_py(op.bl_idname)
    if cls is not None and callable(getattr(cls, "draw", None)):
        try:
            cls.draw(_Op(op, col), context)
            return
        except Exception:
            traceback.print_exc()
    col.use_property_split = False          # the window is narrow: the names inside the fields
    col.use_property_decorate = False
    for name in _visible(op):
        col.prop(op.properties, name)


def is_float_area(area):
    if area is None or area.type != 'TEXT_EDITOR':
        return False
    sp = area.spaces.active
    return not sp.show_region_header and not sp.show_region_footer and sp.show_region_ui \
        and _is_float_window_area(area)


def _is_float_window_area(area):
    for w in bpy.context.window_manager.windows:
        if w.parent is not None and len(w.screen.areas) == 1 and w.screen.areas[0] == area:
            return True
    return False


class SURFCORE_PT_float_options(bpy.types.Panel):
    bl_space_type = 'TEXT_EDITOR'
    bl_region_type = 'UI'
    bl_category = CATEGORY
    bl_label = TITLE
    bl_options = {'HIDE_HEADER'}

    @classmethod
    def poll(cls, context):
        return is_float_area(context.area)

    def draw(self, context):
        draw_options(self.layout, context)


class SURFCORE_OT_float_options(bpy.types.Operator):
    """Show the options of the last Surfcore tool in a floating window"""
    bl_idname = "surfcore.float_options"
    bl_label = "Show Tool Options"

    def execute(self, context):
        p = prefs()
        if p is not None:
            p.float_options = True
        _st["closed"] = None
        if find_window(context.window_manager) is None:
            open_window(context.window_manager)
        return {'FINISHED'}


# ---------------------------------------------------------------------------- the window

def shown(context):
    """True while the floating window is open (it then shows Trim Control instead of the palette)."""
    return enabled() and _st["win"] is not None and find_window(context.window_manager) is not None


def main_window(wm):
    return next((w for w in wm.windows if w.parent is None), None)


def find_window(wm):
    for w in wm.windows:
        if w.parent is not None and len(w.screen.areas) == 1 and is_float_area(w.screen.areas[0]):
            return w
    return None


def open_window(wm):
    win = main_window(wm)
    if win is None:
        return None
    area = min(win.screen.areas, key=lambda a: a.width * a.height)
    region = next((r for r in area.regions if r.type == 'WINDOW'), area.regions[0])
    before = {w.as_pointer() for w in wm.windows}
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.screen.area_dupli('INVOKE_DEFAULT')
    new = next((w for w in wm.windows if w.as_pointer() not in before), None)
    if new is None:
        return None
    a = new.screen.areas[0]
    a.type = 'TEXT_EDITOR'
    # region visibility changes need their window and area in the context (Blender re-initialises
    # the area); from a timer there is none
    with bpy.context.temp_override(window=new, area=a, region=a.regions[-1]):
        sp = a.spaces.active
        sp.text = None
        sp.show_region_header = False
        sp.show_region_footer = False
        sp.show_region_ui = True
    _st["win"] = new.as_pointer()
    _st["hwnd"] = None
    _st["placed"] = False
    return new


def close_window(wm):
    w = find_window(wm)
    if w is None:
        return
    with bpy.context.temp_override(window=w, area=w.screen.areas[0]):
        bpy.ops.wm.window_close()
    _st["win"] = None


def _set_hud(wm, hide):
    win = main_window(wm)
    if win is None:
        return
    for a in win.screen.areas:
        if a.type != 'VIEW_3D':
            continue
        sp = a.spaces.active
        k = sp.as_pointer()
        if hide:
            if k not in _st["hud"]:
                _st["hud"][k] = sp.show_region_hud
            want = False
        elif k in _st["hud"]:
            want = _st["hud"].pop(k)
        else:
            continue
        if sp.show_region_hud != want:
            region = next((r for r in a.regions if r.type == 'WINDOW'), None)
            with bpy.context.temp_override(window=win, area=a, region=region):
                sp.show_region_hud = want


def _redo(wm):
    win = main_window(wm)
    area = next((a for a in win.screen.areas if a.type == 'VIEW_3D'), None) if win else None
    if area is None:
        return
    region = next(r for r in area.regions if r.type == 'WINDOW')
    _st["redo"] = True
    try:
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.ed.undo_redo()
    except RuntimeError as e:
        print("Surfcore tool options:", str(e).splitlines()[-1])
    finally:
        _st["redo"] = False


# ---------------------------------------------------------------------------- Win32: title, size, place

def _win32():
    if sys.platform != "win32":
        return None
    import ctypes
    return ctypes


def _hwnd(wm):
    ct = _win32()
    if ct is None:
        return None
    import ctypes.wintypes as W
    u32 = ct.windll.user32
    pid = ct.windll.kernel32.GetCurrentProcessId()
    found = []

    @ct.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    def cb(h, _):
        p = W.DWORD()
        u32.GetWindowThreadProcessId(h, ct.byref(p))
        if p.value == pid and u32.IsWindowVisible(h) and u32.GetWindow(h, 4):     # GW_OWNER: a child window
            n = u32.GetWindowTextLengthW(h)
            b = ct.create_unicode_buffer(n + 1)
            u32.GetWindowTextW(h, b, n + 1)
            if b.value in (TITLE, "Text Editor"):
                found.append(h)
        return True
    u32.EnumWindows(cb, 0)
    return found[0] if len(found) == 1 else None


def _place(wm, w):
    """Title the window; put it where it was last time, else at the top right of the 3D view."""
    ct = _win32()
    if ct is None:
        _st["placed"] = True
        return
    import ctypes.wintypes as W
    u32 = ct.windll.user32
    h = _st["hwnd"]
    if not h or not u32.IsWindow(h):
        h = _st["hwnd"] = _hwnd(wm)
    if not h:
        return
    n = u32.GetWindowTextLengthW(h)
    b = ct.create_unicode_buffer(n + 1)
    u32.GetWindowTextW(h, b, n + 1)
    if b.value != TITLE:
        u32.SetWindowTextW(h, TITLE)
    if _st["placed"]:
        r = W.RECT()
        if u32.GetWindowRect(h, ct.byref(r)):
            rect = (r.left, r.top, r.right - r.left, r.bottom - r.top)
            if rect != _st["rect"]:
                _st["rect"] = rect
                p = prefs()
                if p is not None:
                    p.float_rect = rect
        return
    rect = None
    p = prefs()
    if p is not None and p.float_rect[2] > 50:
        rect = tuple(p.float_rect)
        r = W.RECT(rect[0], rect[1], rect[0] + rect[2], rect[1] + rect[3])
        if not u32.MonitorFromRect(ct.byref(r), 0):          # MONITOR_DEFAULTTONULL: off every screen
            rect = None
    if rect is None:
        main = main_window(wm)
        mh = u32.GetParent(h) or u32.GetWindow(h, 4)
        pt = W.POINT(0, 0)
        u32.ClientToScreen(mh, ct.byref(pt))
        cr = W.RECT()
        u32.GetClientRect(mh, ct.byref(cr))
        ui = bpy.context.preferences.system.ui_scale
        side = next((r.width for r in w.screen.areas[0].regions if r.type == 'UI'), int(240 * ui))
        width, height = side + int(56 * ui), int(430 * ui)
        x, y = pt.x + cr.right - width - int(300 * ui), pt.y + int(110 * ui)
        a = next((a for a in main.screen.areas if a.type == 'VIEW_3D'), None) if main else None
        if a is not None:
            side = next((r.width for r in a.regions if r.type == 'UI'), 0)
            x = pt.x + a.x + a.width - side - width - int(10 * ui)
            y = pt.y + (cr.bottom - (a.y + a.height)) + int(60 * ui)
        rect = (x, y, width, height)
    u32.SetWindowPos(h, 0, int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3]), 0x0004 | 0x0010)  # NOZORDER|NOACTIVATE
    _st["rect"] = rect
    _st["placed"] = True
    owner = u32.GetWindow(h, 4)
    if owner:
        u32.SetForegroundWindow(owner)       # keep working in the main window (the new window took the focus)


# ---------------------------------------------------------------------------- the timer

def _update():
    wm = bpy.context.window_manager
    if wm is None:
        return
    w = find_window(wm)
    if not enabled():
        if w is not None:
            close_window(wm)
        _set_hud(wm, False)
        return
    op, live = current(wm)
    trim = _trim_active()
    key = _key(op)
    if w is None:
        if _st["win"] is not None:            # the user closed it: hidden until the next tool
            _st["win"] = None
            _st["closed"] = _st["shown"]
        if (op is not None or trim) and (key != _st["closed"] or trim):
            if open_window(wm) is not None:
                _st["closed"] = None
                return                          # the rest in the next tick, once the window is set up
        _set_hud(wm, False)
        return
    _st["win"] = w.as_pointer()
    a = w.screen.areas[0]
    if _st["shown"] != key or trim != _st.get("trim"):
        a.tag_redraw()
    _st["shown"] = key
    _st["trim"] = trim
    reg = next((r for r in a.regions if r.type == 'UI'), None)
    if reg is not None and reg.active_panel_category != CATEGORY:
        try:
            reg.active_panel_category = CATEGORY
        except (TypeError, ValueError):
            pass
    _place(wm, w)
    _set_hud(wm, op is not None and live)
    # an option changed in the window: run the tool again with it (undo, redo)
    if op is None or not live:
        _st["snap"] = None
        return
    vals = _values(op)
    snap = _st["snap"]
    if snap is None or snap[0] != key:
        _st["snap"] = (key, vals)
        return
    if snap[1] != vals and not trim:
        _redo(wm)
        op2, _live2 = current(wm)
        _st["snap"] = (_key(op2), _values(op2)) if op2 is not None else None
        a.tag_redraw()


def _tick():
    try:
        _update()
    except Exception:
        traceback.print_exc()
    return TICK


@bpy.app.handlers.persistent
def _on_load(_dummy):
    _st.update(win=None, shown=None, closed=None, snap=None, hwnd=None, placed=False)
    _st["hud"].clear()


CLASSES = (SURFCORE_PT_float_options, SURFCORE_OT_float_options)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.app.handlers.load_post.append(_on_load)
    if not bpy.app.timers.is_registered(_tick):
        bpy.app.timers.register(_tick, first_interval=0.5, persistent=True)


def unregister():
    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
    if _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    try:
        wm = bpy.context.window_manager
        _set_hud(wm, False)
        close_window(wm)
    except Exception:
        traceback.print_exc()
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
