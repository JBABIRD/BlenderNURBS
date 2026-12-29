# SPDX-License-Identifier: GPL-3.0-or-later
"""What is picked, for the modules shared with Surfcore Surfacing (switches, shaders): its module of this name without the tools."""
from .cadshare import FOREIGN_CURVE, FOREIGN_SURF, GROUP_KEY, LAYER_KEY
from .grouping import inner_group


def kind_of(ob):
    """CURVE, SURFACE, SHELL, MESH, LIGHT or OTHER; None for what is never picked itself (displays, groups)."""
    if ob.get("sc_display") or ob.get(GROUP_KEY) or ob.get("sc_symm_of"):
        return None
    if ob.type == 'MESH':
        if FOREIGN_SURF in ob or "sc_surface" in ob:
            return "SHELL" if ob.get("sc_shell") else "SURFACE"
        return "CURVE" if FOREIGN_CURVE in ob or "sc_curve" in ob else "OTHER" if "sc_visual" in ob else "MESH"
    return {'CURVE': "CURVE", 'SURFACE': "SURFACE", 'LIGHT': "LIGHT"}.get(ob.type, "OTHER")


def is_reference(ob):
    return ob.library is not None or (ob.instance_type == 'COLLECTION' and ob.instance_collection is not None and ob.instance_collection.library is not None)


def is_templated(ob):
    return bool(ob.get("sc_template"))


def on_reference_layer(ob):
    """In a collection that cannot be picked."""
    import bpy
    if not any(c.hide_select for c in bpy.data.collections):
        return False
    return any(c.hide_select or any(c in up.children_recursive for up in bpy.data.collections if up.hide_select) for c in ob.users_collection)


def object_group(ob):
    return inner_group(ob)


def _layer(ob):
    cols = list(ob.users_collection)
    return next((c for c in cols if c.get(LAYER_KEY)), cols[0] if cols else None)


def same_set(context, ob, mode):
    """Everything visible that shares the shader ("SHADER") or the layer of `ob`."""
    from .shaderlib import shader_on, takes
    obs = [o for o in context.visible_objects if not is_templated(o) and takes(o)]
    if mode == "SHADER":
        want = shader_on(ob)
        return [o for o in obs if shader_on(o) == want]
    lay = _layer(ob)
    return [o for o in obs if _layer(o) == lay]


def group_members(g):
    """A group and what is visible in it."""
    return [c for c in g.children_recursive if not c.get("sc_display") and c.visible_get()] + [g]


def apply_pick(context, obs, _how="REPLACE"):
    """Pick these objects and nothing else."""
    from .shaderlib import pick_only
    pick_only(context, obs)
