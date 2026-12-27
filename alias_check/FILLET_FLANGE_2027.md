<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Surfaces > Rolled Edge > Fillet Flange, Alias 2027.1 (2026-12-08)

Option window "Fillet Flange Control" (defaults): Wall: Type Normal (/ Draft: Draft Angle, Draft Vector X / Y / Z /
View / Picked), Angle 0, Shift Method Flange+Fillet (/ Off / Fillet Only), Flip off. Fillet: Continuity G1 Circular
(Radius 10) / G1 Tangent / G2 Curvature (Specify Center radius 5, Form factor 0.5), Flip off. Flange: Type Sweep
angle (/ Parting line), Sweep Angle 90, Create Flange on, Length 10, Explicit Control off. Prompt "Pick input surface
curves."; a pick shows the profile, Build makes a group Fillet_Flange: Fillet_srf (degree 5 x 5) and Flange_srf
(5 x 1), U along the curve, V from the contact; it also leaves the fillet's contact line on the surface as a new
curve on surface (degree 1 on a straight line, cubic otherwise).

Test 1: flat bicubic plate 200 x 200 mm (z 0, normal +z), curve on surface u = 0.5 (x = 100, +y, made with
AlToolProject). All results 1 span along (6 rows at y 0, 40 .. 200), non-rational. First CV row (x, z) and the
flange's far end:
- defaults (G1 Circular r 10, 90, Flange+Fillet, length 10): (110,0) (106.85841,0) (103.70968,1.2337)
  (101.2337,3.70968) (100,6.85841) (100,10); flange (100,10) -> (100,20).
- G1 Circular r 15, sweep 60, length 20: (122.990381,0) (119.848788,0) (116.705842,0.822467) (113.854547,2.468663)
  (111.570796,4.779301) (110,7.5); flange end (100,24.820508).
- G1 Tangent (5, 0.5), 60, Fillet Only, 20: (106.43101,0) (104.43357,0) (102.961964,0.396718) (102.078091,0.907023)
  (100.99872,1.983111) (100,3.712945); flange end (90,21.033453).
- G1 Tangent, 90, Off, 20: (107.435942,0) (104.326287,0) (102.090561,0.939913) (100.939913,2.090561) (100,4.326287)
  (100,7.435942); flange end (100,27.435942).
- G2 Curvature (5, 0.5), 60, Off, 20: (112.702766,0) (109.456317,0) (107.021479,0) (105.615726,0.811612)
  (104.398307,2.920243) (102.775082,5.731751); flange end (92.775082,23.052259).
- the same with Fillet Flip: x mirrored about 100 (87.297234 .. 97.224918), still up; with Wall Flip: z negated.

Rules (exact to 3e-6 mm on all of these):
- G1 Circular: a degree-5 Bezier arc: tangent arms r theta / 5, curvature 1/r at both ends, the tangential part of
  the second CVs such that the middle point lies on the circle (Surfcore's arc_three_points of degree 5 differs by
  up to 0.05 mm).
- G1 Tangent / G2 Curvature: the sections Surface Fillet uses (g1_tangent_shape, curvature_shape with two CVs per
  tangent line) for the corner angle 180 - sweep, scaled so that the radius of curvature in the middle is the
  Center radius.
- Side: the profile starts on the side t x n of the curve (t its direction, n the surface normal), runs back
  toward the curve and turns toward n. Fillet Flip: the other side; Wall Flip: turns against n.
- Shift Method: Off: the contact where a 90-degree section would touch the wall (the plane through the curve along
  n; for 90 degrees the three methods agree); Fillet Only: the fillet's end over the curve; Flange+Fillet: the
  flange's end over the curve.

Test 2: doubly curved plate (CV z = [0,18,18,0][i] + [0,6,-6,0][j]), a cubic line (100,-10) (70,60) (140,130)
(100,210) projected along -z (Alias' curve on surface: cubic, 22 CVs), defaults. Fillet_srf 5 x 5 with 2 spans
along (knots 0 10.0168 20.0337 = the curve's length in cm), 7 x 6 CVs; Flange_srf 5 x 1 with the same knots.
- The first section lies in the plane across the curve at its start; its contact is on the surface, the arc's
  centre (contact + r x the surface normal there) is exactly r from the wall plane (the ball touches the wall),
  the arc lies in the plane of the normal at the contact and the flange runs along that normal.
- The last row is where the contact reaches the surface's edge (y = 200), before the curve's end.
- Alias' 2 spans lie up to 0.080 mm (mean 0.020) from the exact sections.

Surfcore v0.209.0 (fflange.py, palette Fillet Flange): these rules; sections at 81 stations along the curve, the
contact solved on the surface, the CV rows fitted along (degree 5, uniform spans) with the first and last rows
exact, the fewest spans within the position tolerance (0.01 mm: 4 spans on test 2, Alias 2; Alias' span rule not
found). Test 2: first section within 0.002 mm of Alias, Alias' surface within 0.08 mm of Surfcore's. Not built:
Wall Type Draft, Wall Angle, Flange Type Parting line, Explicit Control, the Specify options other than Center
radius. Not compared: G1 Tangent / G2 Curvature and the shift methods on curved surfaces (there Surfcore shifts the
contact by the flat profile's width; G2 sections do not take the surface's curvature), Create Flange off with
Flange+Fillet (Surfcore then shifts by the fillet only).

## Explicit Control (Alias 2027.1, 2026-12-09; data fillet_flange_explicit_2027.json)

Options (Explicit Control on): (Length) U Degree 5, (Section) V Degree 5, Max. Spans 100. V Degree takes 3 .. 6
(2 becomes 3, 7 becomes 6); U Degree took 1 .. 9. Also in the window: Surface Structure (Surface Type Multiple
surfaces, Bezier Surfaces off, Short Edge Tolerance 0.01). Test 2 (doubly curved plate), G1 Circular defaults:
- Sections: V 3 is one cubic span, the standard arc: arms 4/3 tan(sweep / 4) r (first row exact to 1.3e-6 mm).
  V 6: arms r sweep / 6 and curvature 1/r at both ends (as the degree-5 arc), but not the degree-5 arc raised (0.0036
  mm off) and not symmetric (second-CV tangential excess 0.00103 / 0.00241): a fit of the free CVs; its curve lies
  within 3e-6 mm of the circle.
- Spans along are halved from one span: each round halves every span that fails the tolerance, left to right,
  until Max. Spans (U 3: breaks 1/8 1/4 1/2 3/4 7/8; Max 5: 1/8 1/4 1/2 3/4; Max 4: 1/4 1/2 3/4; Max 3: 1/4 1/2).
  U 1: 100 spans (cap); U 2: 12 (1/16 .. 7/8); U 3: 6; U 4: 4 (quarters); U 5: 2 (as with Explicit Control off);
  U 6, 7, 9: 1. V 3 with U 3 or 5 gives the same breaks as V 5.
- The tolerance and error measure are not found: with Surfcore's fit (least squares of the CV tracks, rows at the
  ends exact) no single tolerance gives all of these counts, whatever the measure (section points, CVs, edges,
  flange end, RMS; dense stations or 4 .. 11 samples per span): U 2's eighths need a split at 0.0180 mm and none at
  0.0187, U 3 needs a tolerance below 0.049 and U 5 one above.

Surfcore v0.238.0: Explicit Control with these options; V 3 the cubic arc, V 6 G2 ends with arms r sweep / 6 and the
middle CVs by least squares of the radial error (within 0.0008 mm of Alias' CVs), V 4 likewise (not compared with
Alias); G1 Tangent / G2 Curvature sections of other degrees: degree raised exactly or lowered by least squares (not
compared). Along: Alias' halving with 5 x the position tolerance (0.05 mm): Alias' counts for U 4 and U 5 (also with
Explicit Control off: 2 spans, before 4), not for U 2 / 3 / 6.

## Wall Angle, Wall Type Draft, shift fallback (Alias 2027.1, 2026-12-14)

Flat bicubic plate 80 x 80 mm (x 0 .. 80, y -310 .. -390, z 0; its normal along -z), curve on surface u = 0.5
(x = 40, running +y), G1 Circular r 10, Flange+Fillet unless noted. The profile starts on the -x side (t x n) and
turns toward -z. First CV, fillet end and flange end (x, z):
- Normal, Angle 0, sweep 90, length 10: (30, 0) (40, -10) (40, -20).
- Angle 20: (32.997925, 0) (42.997925, -10) (42.997925, -20); Angle 40: (35.336923, 0) (45.336923, -10)
  (45.336923, -20). The section's shape is unchanged; the ball (centre contact + r n) touches the wall tilted by
  the angle away from the fillet: contact r (1 - sin a) / cos a from the curve (7.0021, 4.6631).
- Angle 20, sweep 60, length 20: (29.463747, 0) (38.124001, -5) (48.124001, -22.320508): the flange's end lies on
  the tilted wall (40 + 22.3205 tan 20). Fillet Only: (33.159597, 0) (41.819851, -5) (51.819851, -22.320508): the
  fillet's end on the wall. Angle -20: (13.215745, 0) (21.875999, -5) (31.875999, -22.320508).
- Angle 0, sweep 60, length 1: (30.839746, 0) (39.5, -5) (40, -5.866025): no clamp, the flange's end over the curve.
- Angle 0, sweep 120, length 10: (30, 0) (38.660254, -15) (33.660254, -23.660254): the Off position (ball touching);
  the flange's end over the curve would put the arc past the wall. Likewise Angle 20 with sweep 90 (the flange's
  end on the tilted wall would need 2.72 mm; Alias gives the ball touching, 7.0021).
- Wall Type Draft (Draft Angle, Draft Vector X / Y / Z (default) / View / Picked): Draft Z, Angle 0 equals Normal 0;
  Draft Z, Angle 20, sweep 60, length 20 equals Normal 20 exactly (the vector's sense does not matter).

Surfcore v0.331.0: these rules (the wall's normal turned by the angle; the shift from the flat profile, the ball for
G1 Circular; the fallback to Off when the shifted section crosses the wall); all eight cases within 1e-5 mm (smoke
test). Not compared: Draft on curved surfaces or with X / Y vectors, Wall Flip with an angle, G1 Tangent / G2
sections with an angle.

## Flange Type Parting line (Alias 2027.1, 2026-12-14)

Options: Draft Angle 0 (replaces Sweep Angle), Create Flange, Length; prompt "Pick input surface curves and parting
line pull direction vector/plane." Built without picking a vector:
- Flat plate as above (normal -z), Draft 0: the sweep-90 result (within 1e-6 mm). Draft 10: (28.415442, 0)
  (38.263519, -8.263519) (40, -18.111597) = sweep 80, the flange's end over the curve.
- Plate tilted 20 degrees about the curve (z = (x - 40) tan 20, the curve now running -y, the profile on the +x
  side): first CV (52.83644, 4.672082), fillet end (46.408564, -2.988363), flange end (44.672082, -12.83644). The
  flange runs along -z tilted 10 degrees toward the wall (not along the normal), i.e. sweep 60 from the plate; the
  contact 13.660 mm from the curve = sweep-60 Flange+Fillet; the flange's end on the wall along the normal.
So with no vector picked the pull direction is Z (the view here was a top view, so View cannot be ruled out).

Surfcore v0.331.0: Flange Type Parting line, pull vector X / Y / Z (default Z): per station the sweep is the angle
from the surface to the pull vector tilted by the draft; both cases within 1e-5 mm (smoke test).


## Curved surfaces (Alias 2027.1, 2026-12-27, fillet_flange_curved_2027.json: 15 surfaces along the edge of curved plates)

The wall is the surface of its lines through the curve: along the surface's normals there (Type Normal, turned about the curve by Angle), or along the
Draft Vector (turned by Draft Angle). At every station:

- A ball touches the surface and the wall (exact to 0.00001 mm for G1 Circular). The section stands in the plane through the ball's centre and its two
  contacts; this plane is not square to the curve (up to 7.5 degrees off on these plates).
- G1 Tangent and G2 Curvature: the ball is as large as the 90-degree section in that plane needs to touch the wall.
- G2 Curvature: the section starts with the surface's curvature (Surface Fillet's rule, build.rs curvature_section_g2) and ends without any. It keeps the flat
  section's contact distance; its form factor is changed so that the smallest radius of curvature is still the Center radius (0.0002 mm on b0).
- Shift Method: the contact moves along the surface in the ball's plane, the section stays square to the surface there, until the end of the fillet (Fillet Only) or
  of the flange (Flange+Fillet) is over the curve: on the line of the wall through the curve's point whose foot the contact is. If the section
  would then cross the wall, it stays where the ball touches (Off).
- Parting line: the sweep is measured at the contact, not at the curve.
- It runs from where the contact comes onto the surface to where the wall ends (or the contact leaves the surface).

Found on a0 to a5 (a5 only for the wall's tilt) and b0 / b1 (G2 Curvature); a6 and b2 to b7 were predicted.

| | before | now |
|---|---|---|
| a0 defaults | 0.198 | 0.020 |
| a1 G1 Tangent / b7 with sweep 60, Off | 0.048 / 0.091 | 0.021 / 0.021 |
| a2 G2 Curvature / b2 with sweep 60 | 0.317 / 0.796 | 0.080 / 0.028 |
| a3 sweep 60, length 20 | 2.52 | 0.036 |
| a4 the same, Fillet Only | 0.52 | 0.028 |
| a5 Angle 20 / b4 with sweep 60 | 0.195 / 0.67 | 0.016 / 0.020 |
| a6 Draft, Z, 0 degrees / b3 15 degrees, sweep 60 | 1.36 / 0.63 | 0.004 / 0.076 |
| b0, b1 G2 on parabolas (no fit along) | 0.093, 1.26 | 0.0002, 0.0009 |
| b5 Parting line / b6 Wall Flip | 0.72 / 0.97 | 0.018 / 0.044 |

(largest distance of Alias' two surfaces from Surfcore's, mm.) What is left is mostly Alias' own fit along the edge: its first and last rows are met within 0.0002 to
0.005 mm for G1 Circular, in between its one span is up to 0.02 mm off its own sections.

Open: the parameter along the edge (the same place is at a parameter up to 0.03 off; Alias' knots end at about 0.99 x the edge's length), Alias' number of
spans (Draft, Wall Flip: 7 to 12 there, 1 to 3 here), G1 Tangent ends 0.5 mm before the wall does, X / Y vectors on curved surfaces.
Key `"ball": true` (`fflange.rolled_section`); histories without it keep their old sections.
