# SPDX-License-Identifier: GPL-3.0-or-later
"""A symmetric computer mouse's body, X forward, bottom at Z -5: a top, four walls, four corners, one edge fillet round them.

    python examples/mouse_body.py /tmp/mouse        # writes .blend, .stp and pictures, prints the audit

Position and tangent are within the scene's tolerances. Not solved: the edge has 12 spans a piece, and the curvature
differs by 17 % where the edge's ring closes (edge_1 | edge_8)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import surfmodel as sm


def build(rear=28.0, front=24.0, edge=4.0, form=1.0, bulge_rear=6.0, bulge_front=3.0, spans=12):
    """Radii in mm; form: how open the corners' middle is; bulge: how round the back and nose are in plan."""
    xs, crest = (-80, -48, -16, 16, 48, 80), (-4, 38, 52, 42, 27, 17)
    across = ((-46, -17), (-23, -2), (0, 0), (23, -2), (46, -17))
    top = sm.surface("top", 5, 4, [[(x, y, z + d) for y, d in across] for x, z in zip(xs, crest)])

    def wall(name, plan, section):
        x, y = plan[0]
        path = sm.curve(name + "_plan", [(*p, 0) for p in plan])
        return sm.tool("rail", [sm.curve(name + "_section", [(x + a, y + b, z) for a, b, z in section]), path], name)[0]
    side = ((-80, 29), (-40, 34), (0, 28), (40, 30), (80, 29))
    right = wall("right", [(x, -y) for x, y in side], ((0, 0, -5), (0, -1.5, 20), (0, 3, 50)))
    left = wall("left", side, ((0, 0, -5), (0, 1.5, 20), (0, -3, 50)))
    r, f = bulge_rear, bulge_front
    back = wall("back", ((-50 + r, -45), (-65 - r / 3, -15), (-65 - r / 3, 15), (-50 + r, 45)), ((0, 0, -5), (-2, 0, 20), (6, 0, 50)))
    nose = wall("nose", ((56 - f, -45), (62 + f / 3, -15), (62 + f / 3, 15), (56 - f, 45)), ((0, 0, -5), (0, 0, 20), (-4, 0, 50)))

    low = {right: (0, -30, 3), left: (0, 30, 3), back: (-62, 0, 3), nose: (61, 0, 3)}
    corner = lambda a, b, radius, label: sm.fillet([a], [b], radius, label, keep=[(a, low[a]), (b, low[b])], form=form)[0]
    walls = [back, corner(right, back, rear, "corner_rr"), right, corner(right, nose, front, "corner_fr"), nose,
             corner(left, nose, front, "corner_fl"), left, corner(left, back, rear, "corner_rl")]
    sm.fillet([top], walls, edge, "edge", keep=[(top, (0, 0, 45)), *low.items()],
              cut=[(top, (0, -42, 30)), (right, (0, -28, 48)), (left, (0, 28, 48))], explicit_control=True, uniform=True, spans=spans)
    return sm.surfaces()


if __name__ == "__main__":
    import bpy
    out = os.path.abspath(sys.argv[1])
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    body = build()
    print(sm.audit(body).text)
    print("open edges:", sm.open_edges(body))
    bpy.ops.wm.save_as_mainfile(filepath=out + ".blend")
    print(sm.export_step(out + ".stp"), "surfaces in", out + ".stp")
    print("\n".join(sm.render(body, out)))
