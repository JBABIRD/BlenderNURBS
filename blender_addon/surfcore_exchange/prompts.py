# SPDX-License-Identifier: GPL-3.0-or-later
"""What the steps in the view need (shaders dragged onto surfaces, Apply Shaders), without Surfcore Surfacing's tools."""
import contextlib

_UI_REGIONS = {'UI', 'TOOLS', 'HEADER', 'TOOL_HEADER', 'HUD', 'ASSET_SHELF', 'ASSET_SHELF_HEADER', 'FOOTER'}


def set_status(context, text):
    ws = getattr(context, "workspace", None) or context.window.workspace
    try:
        ws.status_text_set(text)
    except (AttributeError, RuntimeError):
        pass


def draw_typed(op):
    """The dialog of a typed input (the operator's `text`): its field takes the keys at once."""
    op.layout.activate_init = True
    op.layout.prop(op, "text")


_running = []                       # [(operator, stop(context))]: the step in the view that runs now


def running(op, stop):
    """A step in the view starts: one that still runs ends."""
    import bpy
    live = {m.as_pointer() for w in bpy.context.window_manager.windows for m in w.modal_operators}
    old, _running[:] = list(_running), [(op, stop)]
    for o, end in old:
        try:
            if o.as_pointer() in live:
                o._sc_stopped = True
                end(bpy.context)
        except ReferenceError:                      # it has ended already
            pass


def stopped(op):
    return getattr(op, "_sc_stopped", False)


def internal():
    return contextlib.nullcontext()


def view_under_mouse(context, event):
    """((region, region_3d), mouse in that region) of the 3D view under the mouse, or None (also over the sidebar, toolbar and headers)."""
    x, y = event.mouse_x, event.mouse_y

    def inside(r):
        return r.width > 1 and r.height > 1 and r.x <= x < r.x + r.width and r.y <= y < r.y + r.height
    for area in context.window.screen.areas:
        if area.type == 'VIEW_3D' and inside(area):
            if any(r.type in _UI_REGIONS and inside(r) for r in area.regions):
                return None
            r = next((r for r in area.regions if r.type == 'WINDOW' and inside(r)), None)
            return None if r is None else ((r, r.data), (x - r.x, y - r.y))
    return None


def _redraw_views(context):
    for w in context.window_manager.windows:
        for a in w.screen.areas:
            if a.type == 'VIEW_3D':
                a.tag_redraw()
