<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Surfaces > Ball Corner, Alias 2027.1 (2026-12-08)

Option window "Ball Corner Control" (defaults, also in tool_option_defaults.json as mo_ballcorner_*): Lock 4th Edge
Ratios on, Start Edge Ratio 0.7, End Edge Ratio 0.7 (pivot_length_start / _end), Build Surface on; Build Surface
Options: Continuity Tangent, Explicit Control off, Max. New Spans 10; Control Options (collapsed). Trim Primary
(trim_primary 1) is not shown in the window but the result is trimmed.

Prompts: "Select 3 transitional intersecting surfaces that meet in the corner and press Go when done." (a plain click
replaces the pick, Shift+click adds; where two surfaces share the clicked edge a chooser lists both), then "Select a
4'th primary surface for the 4'th edge in the corner and press Go when done.", then "Adjust the ball corner result
using the ball corner control window, or press Next to make another ball corner surface." With untrimmed walls (the
fillets lying on top of their surfaces) Alias refuses the primary: "Invalid selection for the primary surface. The
primary surface must have 2 of its boundaries (or curve on surfaces) overlapping the boundaries of 2 different
transitional surfaces."

Test part (mm): floor z 0 (x, y 80 .. 200), wall A x 200, wall B y 200 (both z 0 .. 120), bicubic single-span plates.
Three 10 mm fillets made with the surface_fillet recipe, Trim Automatic: Fillet_srf (floor - wall A, y 80 .. 200),
Fillet_srf#2 (floor - wall B, x 80 .. 200, knots -1 .. 11: Alias carried it past the floor's trim at x 190 to the
wall's end), Fillet_srf#3 (wall A - wall B, z 10 .. 120, the walls already trimmed at z 10). Picks: Fillet_srf#2,
Fillet_srf, Fillet_srf#3, then the floor.

Result: one surface "ball_corner", degree 5 x 5, non-rational, V 1 span across, U 4 spans (Edge Ratio 0.7; knots
0 0.23320 0.49546 0.79161 1) or 3 spans (0.4; 0 0.32385 0.70338 1). U0 = the top edge, U1 = the 4th edge on the
floor, V0 on the first picked fillet. Fillet_srf, Fillet_srf#2 and the floor get a cubic trim curve along the new
edges (the corner piece cut away); Fillet_srf#3 is not changed.
- Top edge: Fillet_srf#3's end at z 10 as Alias' degree-5 circular arc (arms 3.1413; the fillet's own section has
  3.2241), from (190, 200, 10) to (200, 190, 10).
- 4th edge: from (190 - 10 ratio, 190, 0) to (190, 190 - 10 ratio, 0): ratio x radius from the corner of the contact
  lines, tangent to them. CVs (0.7): (183,190) (185.27456,190) (187.58380,189.74806) (189.75370,187.58979)
  (190,185.27103) (190,183); (0.4): (186,190) (187.30731,190) (188.58787,189.85343) (189.85571,188.59062)
  (190,187.30376) (190,186). Not quite scale-invariant (the inner CVs differ by 0.008 x setback).
- Sides: on the fillets exactly (radius 10.000 within 0.0007 on Fillet_srf#2), from the top edge's end (on the wall
  contact) down to the 4th edge's end. At the top they run straight down the section (G1 with Fillet_srf#3), at the
  floor toward the top end's foot on the floor (direction (7, 10) for 0.7, (4, 10) for 0.4). Unrolled on the fillet
  (x along, s across) a cubic with these end tangents fits within 0.021 / 0.014 mm, with arms 0.79 / 0.77 x
  hypot(d, r) at the floor and 0.40 x the section length at the top; Alias' exact rule not found.
- The rows (U = const) lie almost in horizontal planes (z varies by 0.002 across a row).

Full CVs of both results are in dev/smoke_test.py (BALL_CORNER_ALIAS).

Surfcore v0.212.0 (ballcorner.py, palette Ball Corner; Corner Blend still runs the Corner Fill tool): these edges (the
top edge is Fillet_srf#3's own edge; the sides the unrolled cubic; the 4th edge Alias' CVs scaled by the setbacks and
projected onto the primary), the Square through them, its inner CVs solved for G1 on all four sides together
(multiblend._solve), spans added along the sides until the tangent angle is within 0.1 degree; the two fillets and
the primary trimmed (history re-trims them). Same part in Blender (Surfcore's own fillets): Alias' surface within
0.048 mm (0.7; mean 0.009) and 0.051 mm (0.4), the 4th edge's ends exact, tangent within 0.075 / 0.060 degree;
5 / 4 spans where Alias has 4 / 3. Not compared: other radii (the setback's "r" is the fillet's radius; with
fillets of different radii Alias' reference length is not known), corners other than 90 degrees, curved primaries,
Continuity other than Tangent, Explicit Control, Build Surface off, Control Options.

Found on the way (fixed in v0.212.0): Surfcore's second fillet (floor - wall B) ends at the floor's trim (x 190);
its cut on wall B then ended inside the wall and the wall's trim loop came out wrong (a cut through a loop corner
counted twice), and the third fillet between the two trimmed walls failed (its end station on the trim boundary).
