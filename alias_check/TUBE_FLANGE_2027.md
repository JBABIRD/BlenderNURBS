# Tube Flange: recorded in Alias 2027.0.1 (2026-11-09)

Units mm. Input: the edge x = 0 of the floor from FILLET_2027.md (Skin c1 -> c2; c1 is
(0,0,0) (0,100,30) (0,200,30) (0,300,0), degree 3, 1 span). Alias' floor normal points down
(U along the curve x V across the skin).

Alias defaults (dialog): Tube Continuity G1 Circular, Radius 10, Flip off; Flange Type Sweep
angle, Sweep Angle 90, Create Flange on, Length 10. The arrows showed the tube going outward
(-x) and down. Build gives a group `Tube_Flange` with **two surfaces**:

surface | Alias degree (U, V) / spans | Surfcore 0.18.4
--- | --- | ---
tube_srf | 5 x 5 / 1 x 1 | 5 x 5 / 1 x 1
flange_srf | 5 x 1 / 1 x 1 (U along the edge) | 5 x 1 / 1 x 1

Group CV box: Alias (-10, 0, -19.1565) .. (0, 300, 27.2466);
Surfcore (-10, 0, -19.1565) .. (0, 300, 27.0).

So the tube starts on the edge, tangent to the surface, heads away from it and bends 90 degrees
with radius 10 toward the normal side; the flange continues straight for 10. Before 0.18.4
Surfcore centred the arc on the edge, joined tube and flange into one surface and kept the
edge's degree 3.

Open: the box top (27.2466 vs 27.0) differs, so Alias' tube rows are not exactly the
degree-elevated edge; the separate tube/flange boxes in Alias were not read. Surfcore carries the
section with a rotation-minimizing frame from the curve start, not the surface normal at each
station (identical here because the edge is planar).

# Alias 2027.1 (2026-12-08), curves on surface

Flat bicubic plate 200 x 200 mm (z 0, normal +z), curve on surface x = 100 along +y (AlToolProject), defaults
(G1 Circular radius 10, Flip off, Sweep angle 90, Create Flange on, length 10): group Tube_Flange with tube_srf
(5 x 5, 6 x 6 CVs, 1 span along, knots 0 .. 20 = the curve's length in cm) and flange_srf (5 x 1, same knots).
Every tube row (x, z): (100,0) (96.858407,0) (93.709679,1.233701) (91.233701,3.709679) (90,6.858407) (90,10);
the flange (90,10) -> (90,20). So the tube starts on the curve itself, runs along n x t (here -x), turns toward the
normal over the sweep, and its section is Alias' degree-5 arc (the same as Fillet Flange's G1 Circular,
alias_check/FILLET_FLANGE_2027.md), not Surfcore's arc_three_points.

Doubly curved plate (CV z = [0,18,18,0][i] + [0,6,-6,0][j]) with the cubic curve on surface of FILLET_FLANGE_2027.md
test 2: tube_srf 7 x 6 CVs, 2 spans along (knots 0 10.1776 20.3553 cm), the whole curve. The first row starts at
the curve's start (96.372205, 0, 13.482233), the section lies in the plane across the curve, along n x t and the
normal there. Tube Flip: the same side, the arc turns against the normal (first row ends (86.88701, -1.94076,
3.17376), the flange runs down).

Surfcore v0.210.0 (fflange.tube_flange, history rule "STATIONS"): sections at 81 stations, each in the plane across
the curve with the surface normal there, fitted along (degree 5, uniform spans, first and last rows exact, fewest
spans within the position tolerance). Flat plate exact (4e-7 mm); curved plate: first and last rows within 0.0001
mm, Tube Flip's first row too; Alias' surface within 0.1 mm of Surfcore's (Alias 2 spans, Surfcore 4 at 0.01 mm;
the same span difference as Fillet Flange). Side: n x t on a curve on surface; on a surface edge outward (the
2027.0.1 test above: now box top 27.2576 against Alias' 27.2466, before 27.0; the rest of the box and 1 span as
Alias). Tube Flip now keeps the side and turns the arc against the normal (before it also swapped the side).
Builds made before keep their old rule. Not built: Flange Type Parting line, Explicit Control, Tube Flange Range,
Continuity other than G1 Circular (Alias' Continuity list was not opened).

## Parting line and Range (Alias 2027.1, 2026-12-14)

Option window "Tube Flange Control": Tube (Continuity G1 Circular, Radius 10, Flip), Flange (Type Sweep angle /
Parting line, Sweep Angle 90 or Draft Angle 0, Flip, Create Flange, Length 10, Explicit Control), Parting Line
Vector Options (X / Y / Z (default) / View, shown with Parting line), Tube Flange Range (Modify range off; Start 0,
End 1), Surface Structure, Control Options (Variable Radius, Auto Update, Continuity Check).

Plate tilted 20 degrees about the curve: bicubic, x 0 .. 80, y -310 .. -390, z = (x - 40) tan 20 (normal
(sin 20, 0, -cos 20)); curve on surface u = 0.5 (x = 40) running -y. Tube start (40, 0); tube end, flange end (x, z):
- Sweep angle 90: (34.023275, -12.817128), (37.443477, -22.214054): the tube turns 90 degrees to the normal.
- Parting line, Draft 0: (33.420201, -9.396927), (33.420202, -19.396927): the flange along -z, the tube's sweep 70.
- Parting line, Draft 10: (33.572124, -7.660445), (31.835642, -17.508522): the flange along -z tilted 10 degrees
  toward the tube's start direction, sweep 60.
- Sweep angle 90 with Modify range, Start 0.25, End 0.6: the same sections, rows from y = -330 to -358 (knots 20 and
  48 mm along the curve), i.e. fractions of the curve (its length here; the line is evenly parameterised).

Surfcore v0.332.0: these rules (fflange.tube_flange with flange_type / parting_angle / pull_vector / range); the four
cases within 1e-5 mm (smoke test).


## Continuity, and curved surfaces (Alias 2027.1, 2026-12-27, tube_flange_curved_2027.json: 12 cases along the edge of a curved plate)

- Continuity: G1 Circular (Radius) / G1 Tangent / G2 Curvature (Center radius 5, Form factor 0.5): Surface Fillet's sections for the sweep, starting on the edge. G2 Curvature starts with
  the surface's curvature, as in Fillet Flange (FILLET_FLANGE_2027.md, Curved surfaces). First and last rows of CVs exact (0.0000 mm).
- Every section stands square to the edge (Fillet Flange's does not).
- Parting line: the flange's surface, which starts along the tube's end line, has the Draft Angle to the pull vector; the flange is not simply the vector laid into the section's plane
  (up to 1.1 degrees apart here, 0.28 mm). Found with 0 degrees, 10 and -10 predicted: end rows within 0.0001 mm.
- Between the ends Alias' one span is 0.006 to 0.041 mm off its own sections (its fit along the edge); Surfcore's one span is within 0.041 mm of it at the same parameters.
- The knots along run over the edge's length.
- With G2 Curvature the sweep is that of a **circular** tube of the Center radius; the G2 section is then built with that sweep (so its own flange surface has not exactly
  the Draft Angle: -9.7 / -10.8 degrees for -10). Found on t6, confirmed on u2 and u3 (4 more pairs, u0 to u3: Tube Flip, G2 with and without it).
- Tube Flip changes nothing in the rule. All 12 pairs: end rows within 0.001 mm.
- Not recorded: Parting line with G1 Tangent (built like G2), Variable, Specify other than Center radius (Surfcore's Tube Flange does not have it), Chain Select.
Surfcore: option Continuity (default G1 Circular); key `"ball": true` for these rules, older histories keep their flange.
