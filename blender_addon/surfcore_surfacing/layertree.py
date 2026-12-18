# SPDX-License-Identifier: GPL-3.0-or-later
"""Layer folders, subfolders and layers as collections in collections, groups in groups: what files with a nested structure
need on import and export. Shared with Surfcore Exchange: nothing here may need the rest of the add-on."""
import bpy

from .cadshare import DEFAULT_COLLECTIONS, FILE_KEY, FOLDER_NAME_KEY, LAYER_KEY, LEVEL_KEY, _color_tag, layer_name

FOLDER_KEY = "sc_folder"            # on collections: a layer folder (layers.py)
SYMM_KEY = "sc_symm"                # on collections: the symmetry plane of a layer (layersymm.py)
OPPOSITE_KEY = "sc_opposite"        # on surfaces: shown from the other side (visual.py)
STATE_KEY = "sc_layer_state"        # on collections: the layer's State (layers.py)
STATES = ("PICKABLE", "REFERENCE", "INACTIVE")      # as the helper numbers them
PICTURES = "Surfcore Symmetry"      # collections of this name hold Surfcore's mirrored pictures, not objects


def holds_collections(c):
    """Is the collection a layer folder: marked as one, or with collections in it."""
    return bool(c.get(FOLDER_KEY)) or any(not ch.name.startswith(PICTURES) for ch in c.children)


def make_layers(context, d):
    """The file's layer folders, the folders and layers in them as collections in collections, empty ones too, in the order of
    Alias' layer bar. A layer or folder that is already there in the same place is used again (a second import).
    Returns ({layer number: collection}, the numbers of the new ones); objects of the DefaultLayer (0) get no collection."""
    colls, new = {}, set()
    for k, y in d["layers"].items():                     # (parents come first)
        if k <= 0:
            continue
        up = colls.get(y["parent"], context.scene.collection)
        tops = [up]
        if up == context.scene.collection:               # (Blender's own "Collection" counts as the top level, as in an export)
            tops += [c for c in up.children if c.name in DEFAULT_COLLECTIONS and LAYER_KEY not in c]
        c = next((c for t in tops for c in t.children if layer_name(c) == y["name"] and holds_collections(c) == y["folder"]
                  and c not in tops and not c.name.startswith(PICTURES)), None)
        if c is None:
            c = bpy.data.collections.new(y["name"])
            if y["folder"]:
                c[FOLDER_KEY] = True
                c[FOLDER_NAME_KEY] = y["name"]
            else:
                c[LAYER_KEY] = y["name"]
            up.children.link(c)
            new.add(k)
        if y["color"] is not None and "sc_layer_color" not in c:
            c["sc_layer_color"] = list(y["color"])
            c.color_tag = _color_tag(y["color"])
        if not y["folder"]:
            c[LEVEL_KEY] = int(k)
        colls[k] = c
    return colls, new


def _group_chain(ob):
    """The groups around an object, outermost first (an imported file's own group is not one)."""
    out, p = [], ob.parent
    while p is not None:
        if p.type == 'EMPTY' and not p.get(FILE_KEY):
            out.insert(0, p)
        p = p.parent
    return out
