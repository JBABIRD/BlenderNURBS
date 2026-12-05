# SPDX-License-Identifier: GPL-3.0-or-later
"""Transparency of the diagnostic shades (Alias: the Transparency option of Zebra, Iso Angle and Surface Evaluation;
default 0): the shade's surface shader mixed with a Transparent BSDF by the Transparency, the material blended."""

MIX = "SC transparency"
CLEAR = "SC transparent"


def set_transparency(mat, t):
    """Make a shade material t transparent (0: opaque, as before)."""
    nt = mat.node_tree
    if nt is None:
        return
    out = next((n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output), None) or \
        next((n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL'), None)
    if out is None:
        return
    mix = nt.nodes.get(MIX)
    if t <= 0.0:
        if mix is not None:                     # back to the shader alone
            src = mix.inputs[1].links[0].from_socket if mix.inputs[1].is_linked else None
            nt.nodes.remove(mix)
            clear = nt.nodes.get(CLEAR)
            if clear is not None:
                nt.nodes.remove(clear)
            if src is not None:
                nt.links.new(src, out.inputs["Surface"])
        _render_method(mat, False)
        return
    if mix is None:
        if not out.inputs["Surface"].is_linked:
            return
        src = out.inputs["Surface"].links[0].from_socket
        mix = nt.nodes.new("ShaderNodeMixShader")
        mix.name = MIX
        clear = nt.nodes.new("ShaderNodeBsdfTransparent")
        clear.name = CLEAR
        nt.links.new(src, mix.inputs[1])
        nt.links.new(clear.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs["Surface"])
    mix.inputs["Fac"].default_value = float(t)
    _render_method(mat, True)


def _render_method(mat, blended):
    try:
        mat.surface_render_method = 'BLENDED' if blended else 'DITHERED'
    except (AttributeError, TypeError):
        mat.blend_method = 'BLEND' if blended else 'OPAQUE'
