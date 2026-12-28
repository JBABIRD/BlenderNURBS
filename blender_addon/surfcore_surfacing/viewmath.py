# SPDX-License-Identifier: GPL-3.0-or-later
"""Mouse positions as places and directions in space, in double precision (used in place of bpy_extras.view3d_utils).

Blender's own functions go through the inverse of a 32-bit matrix that contains the clip range: in a turned orthographic
view with the default Clip End (1000) they are 11 pixels off at a view distance of 0.5 and more than 100 at 0.05, and in a
perspective view with a very small Clip Start some 3 pixels. Here only the view's rotation, place and scale are used, as
they stand in its two matrices.

A view that is shown stretched (nonprop.py, Set Non Proportional View) has a map of its own (nonpropmath.Map) between its pixels and
space: `stretched` gives it. All functions here answer for the stretched picture then, so whatever takes its mouse and its pixels from this
module works in it; what needs Blender's own matrices asks `projection` and `plane_of` instead of the RegionView3D."""
import numpy as np
from bpy_extras import view3d_utils as _blender
from mathutils import Vector

BACK = 1000.0                    # an orthographic ray starts this many view distances before the view's centre
_maps = {}                       # region pointer -> its map, while that view is shown stretched


def stretched(region):
    """The map (nonpropmath.Map) of a region that is shown stretched, else None."""
    return _maps.get(region.as_pointer()) if _maps and hasattr(region, "as_pointer") else None


def location_3d_to_region_2d(region, rv3d, coord, *, default=None):
    """The pixel of a point in space; `default` behind the viewer."""
    m = stretched(region) if _maps else None
    if m is None:
        return _blender.location_3d_to_region_2d(region, rv3d, coord, default=default)
    return Vector(m.pixels(coord)[0])


def projection(region, rv3d):
    """RegionView3D.perspective_matrix as an array (4 x 4): space to -1 .. 1 across and up the region."""
    m = stretched(region) if _maps else None
    if m is None:
        return np.array(rv3d.perspective_matrix, dtype=np.float64)
    M = np.zeros((4, 4))
    for r, size, length, at in ((0, region.width, m.sx, m.at[0]), (1, region.height, m.sy, m.at[1])):
        M[r, :3] = m.axes[r] * 2.0 / (length * size)
        M[r, 3] = 2.0 * at / size - 1.0 - M[r, :3] @ m.centre
    M[2, :3], M[3, 3] = -m.axes[2] / (region.width * m.sx), 1.0
    M[2, 3] = -M[2, :3] @ m.centre
    return M


def plane_of(region, rv3d):
    """(right, up, orthographic) of a view: the directions along its plane, of length 1."""
    m = stretched(region) if _maps else None
    if m is not None:
        return m.axes[0], m.axes[1], True
    vm = rv3d.view_matrix.to_3x3().transposed()
    return np.array(vm.col[0], dtype=np.float64), np.array(vm.col[1], dtype=np.float64), not rv3d.is_perspective


def _view(region, rv3d, coord):
    """(world from view 4 x 4, x, y): the place under the mouse in view coordinates, in a perspective view at depth -1; None
    where the view has no matrices of its own (stand-ins in tests)."""
    V, W = getattr(rv3d, "view_matrix", None), getattr(rv3d, "window_matrix", None)
    if V is None or W is None:
        return None
    V, W = np.array(V, dtype=float), np.array(W, dtype=float)
    if not W[0, 0] or not W[1, 1]:
        return None
    nx, ny = 2.0 * coord[0] / region.width - 1.0, 2.0 * coord[1] / region.height - 1.0
    i = 2 if rv3d.is_perspective else 3
    s = 1.0 if rv3d.is_perspective else -1.0
    return np.linalg.inv(V), (nx + s * W[0, i]) / W[0, 0], (ny + s * W[1, i]) / W[1, 1]


def region_2d_to_vector_3d(region, rv3d, coord):
    """The direction away from the viewer through the mouse, length 1."""
    m = stretched(region) if _maps else None
    if m is not None:
        return Vector(-m.axes[2])
    v = _view(region, rv3d, coord)
    if v is None:
        return _blender.region_2d_to_vector_3d(region, rv3d, coord)
    inv, x, y = v
    d = inv[:3, :3] @ np.array((x, y, -1.0) if rv3d.is_perspective else (0.0, 0.0, -1.0))
    return Vector(d / np.linalg.norm(d))


def region_2d_to_origin_3d(region, rv3d, coord, *, clamp=None):
    """Where the ray under the mouse starts: the eye, or in an orthographic view a point in front of everything within
    BACK view distances of the view's centre (never farther than Clip End)."""
    m = stretched(region) if _maps else None
    if m is not None:
        return Vector(m.place(coord, BACK * max(rv3d.view_distance, region.width * m.sx)))
    v = _view(region, rv3d, coord) if clamp is None else None
    if v is None or not rv3d.is_perspective and (rv3d.view_perspective == 'CAMERA' or not hasattr(rv3d, "view_location")):
        return _blender.region_2d_to_origin_3d(region, rv3d, coord, clamp=clamp)
    inv, x, y = v
    if rv3d.is_perspective:
        return Vector(inv[:3, 3])
    far = 1.0 / max(abs(rv3d.window_matrix[2][2]), 1e-30)
    z = (np.linalg.inv(inv) @ np.array((*rv3d.view_location, 1.0)))[2]
    return Vector((inv @ np.array((x, y, z + min(far, BACK * rv3d.view_distance), 1.0)))[:3])


def region_2d_to_location_3d(region, rv3d, coord, depth_location):
    """The place under the mouse in the plane through `depth_location` facing the view."""
    m = stretched(region) if _maps else None
    if m is not None:
        return Vector(m.place(coord, float(m.depth(depth_location))))
    v = _view(region, rv3d, coord)
    if v is None:
        return _blender.region_2d_to_location_3d(region, rv3d, coord, Vector(depth_location))
    inv, x, y = v
    z = (np.linalg.inv(inv) @ np.array((*depth_location, 1.0)))[2]
    if rv3d.is_perspective:
        x, y = -x * z, -y * z
    return Vector((inv @ np.array((x, y, z, 1.0)))[:3])
