# SPDX-License-Identifier: GPL-3.0-or-later
"""A table of the file's objects by name, for loops over many objects.

bpy.data.objects.get(name) is a linear search (0.65 ms at 10000 objects). Code that looks up one object per
surface (each surface's display "<name> surface") was therefore quadratic in the scene size: on a real model of tens
of thousands of faces one click froze Blender for about a minute. Inside `with objects_by_name():` (or a function
decorated with `@objects_by_name()`) the lookups use a table made once. Only for code that creates, removes and
renames no objects inside it; no object references outlive the block (safe across undo)."""

import contextlib

import bpy

_tables = []        # per open block: [lookups so far, table or None, {other per-block results}]; nested blocks share
DIRECT = 8          # lookups searched directly before the table is made (a block that needs only a few)


class objects_by_name(contextlib.ContextDecorator):
    def __enter__(self):
        _tables.append(_tables[-1] if _tables else [0, None, {}])
        return self

    def __exit__(self, *exc):
        _tables.pop()
        return False


def active():
    return bool(_tables)


def object_named(name):
    """bpy.data.objects.get(name), from the table while one is active."""
    if not _tables:
        return bpy.data.objects.get(name)
    st = _tables[-1]
    if st[1] is None:
        st[0] += 1
        if st[0] <= DIRECT:
            return bpy.data.objects.get(name)
        st[1] = dict(bpy.data.objects.items())
    return st[1].get(name)


def block_memo():
    """A dict living as long as the outermost open block (for other results a loop over many objects asks for
    again and again, e.g. the objects on unpickable layers), or None outside a block."""
    return _tables[-1][2] if _tables else None
