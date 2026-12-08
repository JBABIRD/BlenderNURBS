<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Surface Edit > Orientation: Reverse Visual Surface Orientation / Reverse Surface UV, Alias 2027.1 (2026-12-08)

Palette: Surface Edit > Orientation (group): Set Visual Surface Orientation, Set Geometric Surface Orientation, Unify
Surface Orientation, Reverse Visual Surface Orientation, Reverse Surface UV. Both Reverse tools prompt "LEFT: examine
normals (tangents for UV). MIDDLE/REVERSE ACTIVE: reverse active. RIGHT/REVERSE ALL: reverse all selected."

Test: a 5 x 4 CV bicubic surface built over the API, picked, then a right click in the view (reverse all selected).
- Reverse Visual Surface Orientation: CVs and knots unchanged; the node's "opposite" flag
  (AlDagNode.get_surface_orientation) goes from 0 to 1 (the surface draws from its back).
- Then Reverse Surface UV: U reversed (CV (0,0) is the old CV (4,0), the knots mirrored), and the opposite flag goes
  back to 0: the geometric normal flips with U and the flag flips with it, so the visible orientation stays.

Surfcore (no visual flag, orient.py / surfedit.reverse_surface): its Reverse Visual Surface Orientation reverses U in
the geometry, so the shown orientation flips as in Alias, but the CVs and knots change where Alias keeps them; Set
Visual Surface Orientation likewise. Matching Alias needs a per-surface visual flag (displays, the Orientation shade,
the diagnostics, the IGES shells' face orientation) and a Reverse Surface UV tool: not built, left for a decision.
