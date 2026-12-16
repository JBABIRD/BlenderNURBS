<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Surface Edit > Orientation, Alias 2027.1 (2026-12-08; measured again with the mouse 2026-12-16)

Group in the palette: Set Visual Surface Orientation, Set Geometric Surface Orientation, Unify Surface Orientation,
Reverse Visual Surface Orientation, Reverse Surface UV.

A surface has a geometric orientation (du x dv of its CVs) and an "opposite" flag (AlDagNode.get_surface_orientation).
The visual normal is the geometric one, turned round while the flag is 1. Test surfaces: 4 x 4 CV bicubic plates, flat and
with a bump, built over the API with the flag 0 and 1; flags and CVs read back over the API after each tool.

## The tools

- **Set Geometric Surface Orientation** ("Use mouse to orient normals: [Left - towards camera] [Middle - away from
  camera]"): while it runs every surface is shaded by its geometric normal, front blue, back red. A click on a surface that
  faces the wrong way exchanges U and V (CV (0, 0) stays) and sets the flag to 0; a surface that faces right already stays
  as it is, its flag too (also when it is 1).
- **Set Visual Surface Orientation**: the same by the visual normal, front blue, back yellow; a click sets or clears the
  flag only. CVs and knots stay.
- **Reverse Visual Surface Orientation** ("LEFT: examine normals. MIDDLE/REVERSE ACTIVE: reverse active.
  RIGHT/REVERSE ALL: reverse all selected."): the flag of the active or of all picked surfaces is toggled. Options: Display
  normal(s): All Intersecting / Closest To Eye (default), for the arrow at the examined point.
- **Reverse Surface UV** ("LEFT: examine tangents ..."): Surface reversal mode Reverse U Direction (default) / Reverse V
  Direction / Swap U And V Directions. Each changes the geometry and sets the flag to 0, whether it was 0 or 1. (The note of
  2026-12-08 that the visible orientation stays was wrong: it came from one surface whose flag was 1 before.)
- **Unify Surface Orientation** (Unify Normals Control): UNIFY_2027.md.

Colours of the tools' shading against Multi Color's grey at the same place: blue x (0, 0.59, 1), red x (0.75, 0.27, 0.27),
yellow x (1.25, 1.25, 0).

## Who follows which orientation

- Visual: Surface Evaluation (Draft Angle), Curvature Evaluation (Princ. Max), Multi Color > Show Orientation Visual (back
  yellow).
- Geometric: Show Orientation Geometric (back red), Surface Offset and Object Edit > Offset (a flagged plate is offset along
  du x dv).
- The flag is kept by: copy and paste, NURBS to Bezier (every piece), Detach (both pieces), Object Edit > Offset (the copy).
  Surface Offset's new surface has the flag 0.
- Not known: what the IGES export writes for a flagged surface (the Learning Edition exports .wire only).

## Surfcore v0.424.0

`visual.py`: the key `sc_opposite` on the cage. The display mesh of such a surface is wound the other way round with its
normals negated, so all shades that use the normals follow; Curvature Evaluation and Draft Angle (shade and curves) use the
visual normal, Show Orientation Geometric turns it back. `orient.py`: the two click tools with Alias' shading;
`surfcore.reverse_visual`, `surfcore.reverse_surface_uv`, `surfcore.unify_normals` in surfedit.py. Modelling tools and the
IGES / STEP files use the geometry. Smoke tests "Visual orientation", "Orient normals", "Unify Alias"; the click tools,
their colours, undo and both Show Orientation modes were tried with the mouse in the live Blender.
Not built: the arrows at the examined point of the two Reverse tools (Show Orientation shows the sides instead). Both work on
the picked surfaces at once (Alias' Reverse All).
