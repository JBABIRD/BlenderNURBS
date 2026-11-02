# SPDX-License-Identifier: GPL-3.0-or-later
from collections.abc import Mapping, Sequence

from gpu.types import GPUBatch, GPUShader

def batch_for_shader(
    shader: GPUShader, type: str, content: Mapping[str, Sequence[Sequence[float]]]
) -> GPUBatch: ...
