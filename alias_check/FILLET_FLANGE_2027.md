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
