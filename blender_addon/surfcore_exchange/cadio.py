# SPDX-License-Identifier: GPL-3.0-or-later
"""An object's material, for the Shader Library (Surfcore Surfacing's module of this name also has its diagnostic shades)."""
COLOR_MAT_KEY = "sc_color_material"         # (on Surfcore Surfacing's surfaces: the material's name)


def _ours(m):
    """One of the display materials of Surfcore Surfacing."""
    return m.name.startswith("Surfcore ") and "sc_shader" not in m and "sc_shader_from" not in m


def diagnostic_shade_on(_scene):
    return False


def own_material(disp):
    """The material something is drawn with, None for the plain one."""
    m = next((s.material for s in disp.material_slots), None)
    return m if m is not None and not _ours(m) else None


def set_display_material(ob, mat):
    """Draw a surface with `mat`; None: with none."""
    from . import display_child
    from .shaderlib import _set_mesh
    disp = display_child(ob)
    if disp is None or disp.data.library is not None:
        return
    if disp != ob:
        if mat is not None:
            ob[COLOR_MAT_KEY] = mat.name
        else:
            ob.pop(COLOR_MAT_KEY, None)
    if mat is not None:
        _set_mesh(disp, mat)
    elif len(disp.material_slots):
        for s in disp.material_slots:
            if s.link == 'OBJECT':
                s.material = None
                s.link = 'DATA'
        if disp.data.users > 1:                     # (others share the mesh: only this object changes)
            for s in disp.material_slots:
                s.link = 'OBJECT'
                s.material = None
        else:
            disp.data.materials.clear()
