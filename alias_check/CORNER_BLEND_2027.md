<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Surfaces > Corner Blend, Alias 2027.1 (2026-12-08, solved 2026-12-16)

Option window "Corner Blend Control" (defaults): Continuity Type G1 Tangent, Explicit Control off. 3 Surface Blend
Options: Base Curve Type Freeform, Base Blend Control Form Factor, Form Factor 1.0, Side A Param 0.5, Side B Param
0.5, Align Base Edge off, Planarize U Hull off. 4 Surface Blend Options: Edge Shape 1 .. 4 = 1.0. After the picks
also Blending Options: U Blend 0.5, V Blend 0.7, Middle Edge Shape 1.0. Buttons Update, Undo All, Next.

Prompts: "Select 3 or 4 intersecting blend surfaces, then click Accept." -> "Select base surface, then click
Accept." -> "Change parameters, then click Build." (no Build button appeared; Update stayed disabled).

Test: the Ball Corner part (three 10 mm fillets made with the surface_fillet recipe, Trim Automatic). Picked the
three fillets, Accept, base Fillet_srf#3 (Accept: nothing), then Fillet_srf#2 (Accept: the Build prompt). Nothing
was built. Probably the blends must cross each other (untrimmed, overlapping in the corner), or Build is elsewhere;
not tried further. Surfcore's Corner Blend still runs Corner Fill (three degree-7 patches).

Second try (2026-12-09): three untrimmed 10 mm fillets (Trim Off) overlapping in the box corner, picked (Shift+click
adds), Accept; base surface: Fillet_srf#2 (Accept: nothing), the floor (not taken), Fillet_srf (Accept: "Change
parameters, then click Build."). No Build button showed; Update stayed disabled; Next built nothing. The API docs
of the Alias MCP have no entry for Corner Blend. Still no result to compare.

## Solved (2026-12-16): how to build it, and the rule

The base surface is the face UNDER two of the blends (the floor), not a blend. Pick the three untrimmed fillets
(Shift+click adds; a chooser opens where a fillet's edge lies on the floor), Accept, pick the floor, Accept (the A and B
manipulators show), Accept again: the surface `cornerblend` is built. With Auto Update on every option rebuilds it.

Test part: floor x -420 .. -20, y 0 .. 300 at z 0; wall A at x = -20, wall B at y = 300; three fillets, Trim Off.
K = the corner of the two fillets' lines on the floor.

| case | result |
|---|---|
| 40 / 40 / 40 mm | degree 5 x 5, 1 x 1 spans; 4th edge starts 18.6676 mm from K on both lines |
| 60 / 60 / 60 mm | the same net, scaled; 28.0014 mm |
| 40 / 60 / 40 mm | 4 x 3 spans; 19.800 mm on both lines = 7/15 of 42.426, the reference length of Ball Corner |

- Side A / B Param are the positions of these two points along the fillets' lines (0.8044 of 300 mm, 0.1467 of 400 mm);
  Side A 0.7 moves the point to y 210.
- Side edges lie on the fillets; unrolled (along, across) a cubic from the point on the floor, heading for the foot of
  the top edge's end, to the top edge, square to it: arms 0.5796 x the distance to that foot and 0.3451 x the section's
  length. Four curves (setbacks 0.33 to 1.25 R): within 0.05 mm (0.11 mm at 1.25 R).
  v0.417.0: better described as the projection onto the fillet of a plane cubic from the top edge's end to the floor point,
  its CVs 0.5523 (a circle's) of the way to the foot: the four curves within 0.0005 R.
- Top edge with the two tops at different heights: unrolled cubic with flat ends, both arms 0.3657 x the width
  (within 0.02 mm).
- 4th edge, Freeform: cubic along the two lines, arms setback / (1.017 + 0.684 x Form Factor) (Form Factor 0.5, 1, 1.5, 2:
  0.735, 0.588, 0.484, 0.419). With unequal setbacks (18.67 / 50 mm) 0.631 on the short and 0.540 on the long side: the factor
  (other / own setback) ^ 0.0785 is fitted to this one case.
- 4th edge, Fillet: an arc of the Base Radius (default 10 mm); Form Factor 2 gives arms of 0.432 (two values, the rule
  between them assumed as for Freeform).
- Inner CVs: beside the sides they move along the fillet, under the top edge down the third fillet, above the base in
  the floor; the lengths along each edge are tabulated in cornerblend.py from the 40 mm result. Alias fits the surface to
  a tolerance (spans added by bisection), so the CVs of cases with more spans are not reproduced one by one.
- U Blend 1 and V Blend 1 change only these inner CVs (up to about 2 mm); Middle Edge Shape 0.5 and Align Base Edge
  changed nothing on this part. G2 Curvature: 12 x 11 spans, graded toward the ends.
- The fillets are trimmed; the floor, which runs on under the untrimmed fillets, is not (API: trimmed 0): it gets a
  curve on surface.

Surfcore against Alias (largest distance between the surfaces): 0.12 mm on three 60 mm radii, 0.64 mm on 40 / 60 / 40 mm.
Tangent within 0.1 degree, with the single span of Alias on the equal part (0.098 degree).

## Four blend surfaces (2026-12-16)

Pick the four (untrimmed) blends and press Build (it shows as soon as four are picked; no base surface). Test parts: four
degree 3 plates through one point, x/y 200 mm long, 300 mm wide, dropping 120 mm each ("even": four 10 mm fillets) or
120 / 90 / 150 / 110 mm ("uneven": fillets 8 / 12 / 10 / 15 mm between plate n and n + 1), fillets Trim Off.

- One surface, degree 5 x 5, 1 x 1 spans, its corners where neighbouring fillets' long edges cross; the four fillets trimmed.
  The order of the picks makes no difference. Edge Shape 1 .. 4 belong to the blends newest first (here also round the opening).
- Edges: at each corner the edge on one fillet starts exactly in the direction of the neighbouring fillet's long edge (0.000
  degree at all eight ends). Shape: a cubic in the plane square to the mean of the four corner normals, both arms Edge Shape x
  chord / (3 cos^2(turn / 4)) (the Freeform Curve Blend's rule), projected onto the fillet along that normal: within 0.026 /
  0.005 / 0.025 / 0.002 mm at Shape 1, 0.030 at 0.5, 0.039 at 1.7 (Alias' single-span edges are fits themselves). On the even part the
  edges are straight across and Edge Shape changes nothing.
- U Blend 0 / 1 and V Blend 0 / 1 change only inner CVs: the cross arms along an edge between its corner values (U Blend 0.5: 1,
  0.929, 0.880, 0.814; 0: 1, 0.829, 0.720, 0.814; 1: 1, 0.956, 0.924, 0.814 of the first one).
- Blend Trim Type TrimConvert: the blends themselves become untrimmed degree 5 x 5, 1 x 1 span surfaces ending at the new corners
  (same names). Options: TrimConvert, Trimmed Surface (default), Curves on Surface, Off.
- G2 Curvature: 11 x 14 spans, graded toward the ends.

Surfcore v0.419.0 on the uneven part: degree 5 x 5, 1 x 1 spans, tangent within 0.067 degree (Alias' own: 0.137), largest distance
to Alias' surface 0.025 mm.

## Base Blend Control Shape, Planarize U Hull (2026-12-16; the 40 / 60 / 40 mm part, setbacks 19.8 mm)

- Shape: Lock Shape Controls on, Side A / B Shape 1.0. The 4th edge crosses the corner's diagonal where a cubic with both arms
  f x setback does: f = 0.552 at Shape 1, 0.828 at 1.5 = Shape x 0.5523 (the Freeform Curve Blend's rule on a right angle).
  Unlocked, Side A Shape 1.5 acts at the end Side A Param moves, Side B Shape 0.7 at the other (within 0.04 mm).
- Planarize U Hull: each row of CVs from the top edge to the base is laid into the plane through its first two CVs and its
  last one. The CVs slide along the hull segment to the neighbouring row nearer to the side, worked from both sides inward
  (the middle row goes with the last side): reproduces Alias' CVs within 0.0001 mm (moves of up to 0.48 mm).
