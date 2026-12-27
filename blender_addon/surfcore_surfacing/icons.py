# SPDX-License-Identifier: GPL-3.0-or-later
"""The palette icons (icons/<slug>.png, drawn by dev/make_icons.py), loaded as Blender previews."""
import array
import os
import re

_pcoll = None
DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons")


def slug(label):
    return re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")


def load(label):
    """The loaded picture of a label (an ImagePreview), or None when there is none."""
    if _pcoll is None:
        return None
    key = slug(label)
    item = _pcoll.get(key)
    if item is None:
        path = os.path.join(DIR, key + ".png")
        if not os.path.isfile(path):
            return None
        item = _pcoll.load(key, path, 'IMAGE')
        item.icon_size[:]      # reads the picture now (under 1 ms): Blender's background reading can be cut short, the icon then stays blank
    return item


def icon(label):
    """icon_value for a tool label (or a 'tab_*' group name); 0 when there is none (and in the background)."""
    item = load(label)
    return 0 if item is None else item.icon_id


def pixels(label):
    """((width, height), the picture's pixels as floats) of a label, or None when there is none."""
    item = load(label)
    if item is None:
        return None
    px = array.array("f", bytes(4 * len(item.image_pixels_float)))
    item.image_pixels_float.foreach_get(px)
    return tuple(item.image_size), px


def register():
    global _pcoll
    import bpy.utils.previews
    _pcoll = bpy.utils.previews.new()


def unregister():
    global _pcoll
    if _pcoll is not None:
        import bpy.utils.previews
        bpy.utils.previews.remove(_pcoll)
    _pcoll = None
