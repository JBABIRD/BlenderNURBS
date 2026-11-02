# SPDX-License-Identifier: GPL-3.0-or-later
"""Readable, sampled M1 preview in screen pixels; never changes scene geometry.

Existing beveled display curves can become subpixel and disappear under grid axes.
This supplementary overlay comes from the same Rust samples and uses an explicit
in-front display style. It owns one public SpaceView3D draw handler, no input events.
"""

import bpy
import gpu
from gpu_extras.batch import batch_for_shader

from . import CACHE, OWNER, PAYLOAD, _optional_scale, document, sampled_spans, scene_scale

_handle: object | None = None
_key: tuple[int, str, float] | None = None
_batches: list[tuple[str, gpu.types.GPUBatch]] = []
_shader: gpu.types.GPUShader | None = None
_error = ""


def error() -> str:
    return _error


def _draw() -> None:
    global _key, _shader, _error
    context = bpy.context
    space = context.space_data
    if not isinstance(space, bpy.types.SpaceView3D) or not space.overlay.show_overlays:
        return
    scene = context.scene
    payload = scene.get(PAYLOAD)
    cache_name = scene.get(CACHE)
    if not isinstance(payload, str) or not isinstance(cache_name, str):
        _batches.clear()
        _key = None
        return
    cache = bpy.data.collections.get(cache_name)
    if cache is None:
        return
    try:
        scale = scene_scale(scene, _optional_scale(scene))
        key = (scene.as_pointer(), payload, scale)
        if key != _key:
            _batches.clear()
            _error = ""
            if _shader is None:
                _shader = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
            doc = document(scene)
            factor = 1000 * scale
            for entity in doc.entities:
                for strip in sampled_spans(entity.curve):
                    points = [tuple(x / factor for x in sample[2]) for sample in strip]
                    batch = batch_for_shader(_shader, "LINE_STRIP", {"pos": points})
                    _batches.append((entity.id, batch))
            _key = key
        if _shader is None:
            return
        visible = {
            obj.get("entity_id")
            for obj in cache.objects
            if obj.get(OWNER) == cache.get(OWNER)
            and obj.get("cache_kind") == "curve"
            and obj.visible_get()
            and obj.visible_in_viewport_get(space)
        }
        depth = gpu.state.depth_test_get()
        blend = gpu.state.blend_get()
        try:
            gpu.state.depth_test_set("NONE")
            gpu.state.blend_set("ALPHA")
            _shader.bind()
            _shader.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
            _shader.uniform_float("lineWidth", 3.0)
            _shader.uniform_float("color", (0.025, 0.65, 1.0, 1.0))
            for entity_id, batch in _batches:
                if entity_id in visible:
                    batch.draw(_shader)
        finally:
            gpu.state.depth_test_set(depth)
            gpu.state.blend_set(blend)
    except (ValueError, RuntimeError, ArithmeticError) as exc:
        message = "M1 preview overlay unavailable: " + str(exc)
        if message != _error:
            print(message)
        _error = message


def register() -> None:
    global _handle
    if _handle is not None:
        raise RuntimeError("M1 preview overlay already registered")
    _handle = bpy.types.SpaceView3D.draw_handler_add(_draw, (), "WINDOW", "POST_VIEW")


def unregister() -> None:
    global _handle, _key, _shader, _error
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, "WINDOW")
    _handle = None
    _key = None
    _shader = None
    _error = ""
    _batches.clear()
