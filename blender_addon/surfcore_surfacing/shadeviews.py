# SPDX-License-Identifier: GPL-3.0-or-later
"""The 3D views' own look while a diagnostic shade is on: which view had which, also after the file was opened again (a view's address
in memory, by which the shades remember it, is another one then)."""
import uuid

import bpy

SESSION = {"id": uuid.uuid4().hex[:8]}          # another one for every opened file


def key(area):
    """The name under which a shade keeps the look of a view."""
    return f"{SESSION['id']}:{area.as_pointer()}"


def own(saved, views, shaded):
    """[(space, its own look or None)] of the views [(area, space)], from saved {key: look}. After a reload the looks go by the views'
    order; a view opened since gets the first one's. shaded(shading): does a view that is not known by its key show the shade? When the
    shade was switched on in another workspace, its views there get their looks back and the views of this one keep theirs."""
    views = list(views)
    looks = list(saved.values())
    known = any(key(a) in saved for a, _s in views)
    shown = {w.screen for w in bpy.context.window_manager.windows}
    away = [a for s in bpy.data.screens if s not in shown for a in s.areas if key(a) in saved]
    ours = {s for s in shown if s.show_fullscreen or any(key(a) in saved for a in s.areas)}      # (a view filling the window is a new area)
    strange = {a.as_pointer() for s in shown - ours for a in s.areas} if away else set()
    out = []
    for i, (area, sp) in enumerate(views):
        old = saved.get(key(area))
        if old is None and looks and area.as_pointer() not in strange and shaded(sp.shading):
            old = looks[i] if not known and len(looks) == len(views) else looks[0]
        out.append((sp, old))
    return out + [(a.spaces.active, saved[key(a)]) for a in away if a.type == 'VIEW_3D' and a.spaces.active and shaded(a.spaces.active.shading)]


def material(sh):
    return sh.type == 'MATERIAL'


def flat_vertex(sh):
    return (sh.color_type, sh.light) == ('VERTEX', 'FLAT')


@bpy.app.handlers.persistent
def _on_load(*_args):
    SESSION["id"] = uuid.uuid4().hex[:8]


def register():
    if _on_load not in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.append(_on_load)


def unregister():
    if _on_load in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(_on_load)
