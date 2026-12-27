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
5 / 4 spans where Alias has 4 / 3. Not compared: corners other than 90 degrees, curved primaries,
Continuity other than Tangent, Explicit Control, Build Surface off, Control Options (fillets of different radii: see
below).

Found on the way (fixed in v0.212.0): Surfcore's second fillet (floor - wall B) ends at the floor's trim (x 190);
its cut on wall B then ended inside the wall and the wall's trim loop came out wrong (a cut through a loop corner
counted twice), and the third fillet between the two trimmed walls failed (its end station on the trim boundary).

## Fillets of different radii (2026-12-08/09)

Same part; fillets Fillet_srf (floor - wall A) 10 mm, Fillet_srf#2 (floor - wall B) 15 mm, Fillet_srf#3 (walls)
10 mm (test 1), and 15 / 10 / 10 mm (test 2); picks as above, Edge Ratio 0.7.
- Alias' fillets between trimmed surfaces run as far as either surface's trimmed region reaches: Fillet_srf#3 runs
  z 10 .. 120 (wall A trimmed at z 10, wall B at z 15), Fillet_srf#2 to x 200 (the floor trimmed at x 190, the wall
  not). Surfcore since v0.213.0 the same (before: it ended where the first contact left its trim).
- Result: degree 5 x 5, 10 x 10 CVs (test 1; U 5 spans, knots 0.25832 0.38929 0.52027 0.81711; V 5 spans, knots
  0.1995 0.41417 0.64972 0.85301, read on test 2), 11 x 10 in test 2 (U knot 0.90855 more). Full CVs of test 1 in
  dev/smoke_test.py (BALL_CORNER_MIXED_ALIAS).
- Top edge: a curve on the wall fillet from (200, 190, z_A) to (190, 200, z_B), z the tops of the side fillets
  (where the wall fillet's contact line on each wall crosses that side fillet's wall edge); the wall fillet is
  trimmed below it (its curve on surface from u 10.5, v 1 to u 11, v 0). Unrolled on the wall fillet (x across,
  z up) it leaves both ends level (along the section); test 2's top equals test 1's with z -> 25 - z (the same
  x, y), so its shape does not depend on which side is higher: the flat end is on wall A's side in both. A cubic
  with arms 0.525 / 0.40 x the width fits within 0.06 mm; Alias' exact rule not found (not a plane section, not
  sin^2, smoothstep or smootherstep in the angle: 0.42 .. 0.47 mm off).
- 4th edge: ends at (190, 177.57554) and (182.57538, 185) (test 1): 7.4246 mm from the corner of the contact
  lines (190, 185) on both sides = 0.7 x 10.6066 = 0.7 x the top's chord (15) / (2 sin 45 deg). Not symmetric
  about the corner's diagonal (5 spans); Surfcore's equal-radius CV rule is within 0.12 mm of it.
- Sides: the unrolled cubic of the equal case (tangent at B toward the top end's foot, arms 0.79 x hypot(D, h)
  at B and 0.40 x the section length at the top, D the run along the contact line from the top's station) fits
  within 0.025 / 0.038 mm.
- Orientation: here U0 starts on wall A's side (the second picked fillet); in the equal-radius test on wall B's
  (the first picked). Not explained.

Surfcore v0.213.0 builds these edges, solves G1 on all four sides and adds spans along both directions (the top
inside the wall fillet needs them across too): test 1 within 0.1195 mm of Alias' surface (mean 0.024; top 0.040,
sides 0.051 / 0.027, 4th edge 0.12), tangent within 0.073 deg, 6 x 6 spans; test 2's edges within 0.060 / 0.119 /
0.027 / 0.051 mm; the four corners exact; the wall fillet trimmed below the top edge.

## A 105-degree corner (2026-12-09)

Wall A turned 15 degrees about the corner line (from (200, 200) toward (231.06, 84.09)), floor x 80 .. 240, three
10 mm fillets (Automatic trim), the same picks, Edge Ratio 0.7. Alias: degree 5 x 5, 9 x 6 CVs, U knots 0.2332 0.49546
0.79161, the same as the 90-degree result, and every row at the same height (z 10, 9.18206, 7.45748, ... as at 90
degrees). The top edge is the wall fillet's end arc at z 10 from (192.32677, 200) to (201.98598, 192.58823); the 4th
edge's ends (185.32673, 190) and (194.13847, 183.23852) lie 7.000 mm from the contact lines' corner (192.327, 190): the
setback is 0.7 x the radius here too (R = chord / (2 sin(phi / 2)) = 10 with phi 75 degrees). Full CVs in
dev/smoke_test.py (BALL_CORNER_105_ALIAS). Alias' floor - wall B fillet ends at x 200 (CV box (80, 190, 0) ..
(200, 200, 10)); Surfcore's runs to a slanted end (wall contact x 200, floor contact x 220, the floor running on to
x 240), so its isoparms run askew; v0.214.0's Ball Corner takes its sections square to the contact line (a station
is the contact point whose normal plane holds the point), not the isoparms. Result within 0.039 mm of Alias' surface
(mean 0.010, 4th edge 0.004, sides 0.025), the corners exact, tangent within 0.073 deg, 5 spans where Alias has 4.
Not checked: where exactly Alias' fillet ends in this case (only its CV box was read).

## Alias' helper curves and the side edges (2026-12-16, Alias 2027.1)

Show Helper Curves leaves four curves: BallCornerPivotCurve, BallCornerMiddleCurve (the top edge), BallCornerSideHelper0
and 1. A side helper is a plane curve from the top edge's end A to the 4th edge's end B, degree 5, its CVs on the two lines
to the foot of A on the primary: 0.32241 and 0.63147 of the way from each end. The side edge is its projection onto the
fillet (exact; it replaces the fitted unrolled cubic above). The pivot curve is the same on the primary with 0.32241 /
0.625753, toward the corner of the contact lines. Corner Blend's sides follow the same idea with a cubic, 0.5523 of the way
(a circle's), within 0.0005 x the radius.

Surfcore v0.417.0 against Alias' surfaces: 10 mm fillets 0.038 mm (ratio 0.7), 0.012 mm (0.4); 10 / 15 / 10 mm 0.116 mm;
40 mm fillets with Continuity Curvature 0.193 mm (mean 0.055; curvature within 3.9 % of the fillets'), with Explicit Control
3 x 3 one span 0.40 mm (mean 0.08; Alias' own surface there is not checked for tangency in this note). Not reproduced: Alias' span layout
for Curvature and its inner CVs under Explicit Control.

## Explicit Control, measured further (2026-12-16; data only, Surfcore unchanged)

Ten nets on 40 mm fillets in a box corner are in corner_nets_2027.json (5 x 5 at ratios 0.4, 0.5, 0.7, 1.0 and 0.9 / 0.5, 7 x 7, 3 spans along the
sides, the automatic 14 x 7 CVs, Curvature 5 x 5 and 7 x 7). Exact within 0.0001 mm:

- every CV of a row has the height of the row's side CV; the row below the top edge is the top edge moved down;
- the CVs next to a side: T + f (B - T) moved the shortest way onto the line in which the fillet runs at the side's CV, T and B
  that column's CVs on the top and the 4th edge, f the side CV's way across its fillet (seen from above, 0 at the wall, 1
  at the primary). That is all of a 3 x 3 net.
- Degree 5 x 5: the 4th edge is the pivot helper curve itself (arms 0.32241, 0.625753).
- Curvature: the same, and the third CVs from each side lie on the fillets' lines too.

Not found: the columns further in. In the row next to the 4th edge they lie on T + F (B - T) with F below f (column 2: 0.692, 0.682,
0.660, 0.623 at ratios 0.4, 0.5, 0.7, 1.0); in the other rows they are off these lines. Using f there is up to 0.31 mm (ratio 0.7) and
0.81 mm (1.0) from Alias' surface, worse than Surfcore's own solver (0.12 and 0.28 mm), so that stays. Corner Blend's rule does not
fit either. The edges of a 3 x 3 (arms 0.6181 and 0.5161 at the sides, 0.6264 on the primary) are not explained: no least-squares fit of
the degree 5 helpers gives them; Surfcore's 3 x 3 is 0.40 mm (mean 0.09) from Alias'.
Surfcore / Alias, largest distance: 5 x 5 0.12 (ratio 0.7), 0.04 (0.4), 0.05 (0.5), 0.28 (1.0), 0.62 mm (0.9 / 0.5); 7 x 7 0.16; 3 spans 0.12.
The span layout for Curvature was not worked on.

Tried again on 2026-12-27 on the same nets (the four free CVs in the middle and the two beside the 4th edge, which only slide along the line T to B), without a rule:
- the inner CVs from the outer ones by a Coons patch: with cubic blending 0.25 to 3.2 mm off; with six free weights fitted to all five nets 0.004 to 0.11 mm, not exact, so not a rule;
- the least of a sum of squared derivatives (all orders up to 3 each way, any weights): none has its least at Alias' nets;
- the automatic net (14 x 7) sampled as the target: the 5 x 5 net is 0.19 mm from it, and its places along the sides are others.
Still likely: a fit to a target surface that is not shown.

## A 60 degree corner and a curved primary (2026-12-17)

From request surfaces_5 (parts described in the json). `ball_corner_more_2027.json`.

Part 1 (60 degrees, 10 mm): `ball_corner` degree 5 x 5, 5 x 1 spans (knots 0 0.16098 0.31288 0.54934 0.83480 1), U0 the top edge, U1 the 4th edge.
- **Setback 12.1244 mm on both lines = 0.7 x 17.3205 = Edge Ratio x r / tan(half the corner's angle)**: the ratio counts in the distance from the corner of the two
  contact lines to the foot of the top edge's ends (at 90 degrees that is r, as known). 4th edge (29.445, 10) -> (23.383, 20.500), K = (17.3205, 10).
- Top edge: fillet A-B's end at z 10, the same 6 CVs. The two fillets and the floor are trimmed, fillet A-B is not (the prompt says "Closed regions not found.
  Surface unchanged."). Fillet floor-B is not stopped at the corner: its range starts at -3.67 (cm along the wall; the corner is at 0).
Part 2 (curved floor, 40 mm): `ball_corner#2` degree 5 x 5, **18 x 5 spans** (Max. New Spans 10), U0 the top edge.
- K (the contact lines' corner, gap 0.0125 mm) = (-36.8739, -39.6398, -2.5465). 4th edge from (-65.1634, -40.0742, -5.2432) to (-37.3051, -68.0504, -3.0744):
  28.419 and 28.422 mm along the two contact lines (equal), = 0.7 x 40.60. Why 40.60: not found (the part 1 formula with the angle of the two
  lines, 88.2 degrees, gives 41.3).
- The end on the floor-B fillet lies 0.020 mm off that fillet's edge, the other one on it (0.000).
- Top edge: from (-40, 0, 37.324) to (0, -40, 37.329), not level and not plane (CVs up to z 38.77): where the two floor fillets' upper edges meet fillet A-B. Here fillet
  A-B is trimmed too.

### The rules from it, and Surfcore (2026-12-17)
- **Setback = Edge Ratio x (the top edge's chord) / (2 sin(phi / 2)), phi the angle between the two contact lines in their corner K, or 180 degrees less it if that is
  smaller.** One formula for all recorded corners: 60 degrees 17.3205, 90 degrees r, 105 degrees (phi 75) 10.000, 10 / 15 mm fillets 10.6066, the curved floor (88.2) 40.64 against
  40.60 read. Surfcore used the angle the third fillet turns through: the same at 90 and 105, but 10.0 instead of 17.32 at 60 degrees (the corner 5 mm too small).
- **Top edge on a curved floor**: it leaves both ends along the two fillets' wall edges, also where the third fillet ends level; with the arms of the 10 / 15 mm case the largest
  distance is 0.36 mm (with the end edge itself 1.24). The arms are not known exactly.
- **Side helper curves**: the foot lies along the third fillet's own direction from the top's end, not at the nearest point of the primary: sides 0.013 mm (before 1.7).
- 4th edge at 60 degrees: CVs in units of the setbacks 0.2594 / 0.2494, 0.4525 / 0.4702, -0.0088 / 0.0145 (two halves not quite alike) against 0.3259, 0.3491, 0.0363 at 90 and 105. Surfcore takes their
  mean at 60 and goes evenly between 60 and 90: **two points only, not a rule**; below 60 the values for 60.
- Surfcore / Alias, largest (mean) distance: 60 degrees 0.11 (0.022) mm, before 5.1 (0.64); curved floor 0.36 (0.086), before 1.8 (0.43). Corners within 0.04 mm.
  The other recorded corners are unchanged.
