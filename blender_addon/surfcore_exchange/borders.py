# SPDX-License-Identifier: GPL-3.0-or-later
"""Borders of displayed surfaces and rays that meet them, for the Shader Library's step in the view."""
import numpy as np
from mathutils import Vector


def scene_ray_cast(context, depsgraph, origin, direction):
    """Scene.ray_cast that goes through Surfcore Surfacing's mirrored pictures and a studio's floor (key sc_picture)."""
    o, d = Vector(origin), Vector(direction).normalized()
    for _n in range(30):
        res = context.scene.ray_cast(depsgraph, o, d)
        if not res[0] or res[4] is None or not (res[4].original.get("sc_picture") or res[4].original.get("sc_symm_of")):
            return res
        o = res[1] + d * max(1e-6, 1e-5 * (res[1] - o).length)
    return res


def _world_border(_ob, disp):
    """(world points, segment pairs) of a surface's border: the edges of its display mesh that belong to one face."""
    me = disp.data
    ev, li = np.empty(2 * len(me.edges), np.int32), np.empty(len(me.loops), np.int32)
    me.edges.foreach_get("vertices", ev)
    me.loops.foreach_get("edge_index", li)
    pairs = ev.reshape(-1, 2)[np.bincount(li, minlength=len(me.edges)) == 1]
    co = np.empty(3 * len(me.vertices), np.float32)
    me.vertices.foreach_get("co", co)
    M = np.array(disp.matrix_world, dtype=np.float64)
    return co.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3], pairs


def _to_screen(region, rv3d, mw, co):
    """Region pixels of points; rows behind the viewer are NaN."""
    h = np.c_[co, np.ones(len(co))] @ np.array(rv3d.perspective_matrix @ mw, dtype=np.float64).T
    ok = h[:, 3] > 1e-9
    xy = (h[:, :2] / np.where(ok, h[:, 3], 1.0)[:, None] * 0.5 + 0.5) * (region.width, region.height)
    xy[~ok] = np.nan
    return xy
