# SPDX-License-Identifier: GPL-3.0-or-later
"""Points drawn over the view.

`draw` uses Blender's own shaders for points: with the others ('UNIFORM_COLOR', 'SMOOTH_COLOR') a point is one pixel large under Vulkan, whatever
`gpu.state.point_size_set` says (Blender 5.3 on Windows draws with Vulkan, 5.2 with OpenGL, where they do have the size)."""


def draw(points, size, color=None, colors=None):
    """Square points of `size` pixels at `points` (2D or 3D), all in `color` or each in its own of `colors`. The bound shader is another one afterwards."""
    import gpu
    from gpu_extras.batch import batch_for_shader
    if not len(points):
        return
    pos = [tuple(map(float, p)) for p in points]
    gpu.state.point_size_set(size)
    if colors is None:
        sh = gpu.shader.from_builtin('POINT_UNIFORM_COLOR')
        batch = batch_for_shader(sh, 'POINTS', {"pos": pos})
        sh.bind()
        sh.uniform_float("color", color)
    else:
        sh = gpu.shader.from_builtin('POINT_FLAT_COLOR')
        batch = batch_for_shader(sh, 'POINTS', {"pos": pos, "color": [tuple(map(float, c)) for c in colors]})
        sh.bind()
    batch.draw(sh)
    gpu.state.point_size_set(1.0)
