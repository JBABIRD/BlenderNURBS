# Surface Fillet, Variable Fillets (Alias 2027.1, 2026-12-21)

Floor (500..800, 0..300, z 0) and wall (x 700, z -50..100, y 0..300), degree 1 planes made over the API (AlSurface.create, cm).
AlToolSurfaceFillet, nodes [floor, wall], radius 5 mm, variable_fillets True, the other parameters default (Query Edit shows Construction Type Radius,
Section Type G1 Tangent, Default Tangent Offset 5, Form Factor 1.0, Surface Type Single surface):
one surface `Fillet_srf`, degree 5 x 5, 1 x 1 spans, non-rational, u along the fillet with knots 0 .. 30 (its length in cm),
v across 0 .. 1. Its six section CVs (every row the same at y 0, 60, 120, 180, 240, 300 mm):
(695, 0) (696.612033, 0) (698.157355, 0.649663) (699.350337, 1.842645) (700, 3.387967) (700, 5)   (x, z mm)

Surfcore (surface_fillet variable=True, its default Section Type G1 Circular, radius = end_radius = 5 mm, no inner points, Trim Off)
on the same planes: the same CVs
within 1e-6 mm, degree 5 x 5, 1 x 1 spans, non-rational; its u knots run 0 .. 1 (Alias' 0 .. 30: the same surface, another
parameter scale).

Help (Alias 2027, Surface Fillet, Variable Fillets): the blue fillet guide curve (the inputs' theoretical intersection, range 0 .. 1);
a click on it adds a radius manipulator; LMB drag changes the radius, MMB drag the place; typed: click the manipulator's arc (white),
type the size, Enter; click its straight lines, type the position 0 .. 1, Enter.

## Radius points (2026-12-22, typed in the view; data in fillet_variable_2027.json)
Query Edit on Fillet_srf, manipulators added by clicks on the guide line, sizes and positions typed. Start (position 0) is at
y 0, End (1) at y 300; the radius at position p is reached at y = 300 p. The section stays the circular-looking one above
(G1 Tangent with Form Factor 1.0 at 90 degrees). Rows of CVs lie in planes y = const at the knots' Greville points.

| points (position: size mm)  | Alias u spans (knots / 30)                     | Surfcore now (Catmull-Rom law)     |
|-----------------------------|------------------------------------------------|------------------------------------|
| 0: 5, 0.5: 10, 1: 15        | 1                                              | same CVs within 1e-6 mm (G1 Circular; its G1 Tangent section differs) |
| 0: 5, 0.5: 12, 1: 15        | 4 uniform                                      | 4 uniform; contact offsets up to 0.15 mm off |
| 0: 5, 0.3: 12, 1: 15        | 8: .125 .25 .3125 .375 .5 .625 .75 (halved where needed) | law up to 1.57 mm off      |
| 0: 5, 0.3: 12, 0.7: 8, 1: 15| 8 uniform                                      | not built yet                      |

Alias' law (contact offset on the floor = 700 - x of the edge row; at 90 degrees the offset is the radius):
- Linear in the sizes (0.5: 12 gives a shape exactly symmetric about 0.5 after the straight part is taken off, to 2e-4).
- Smooth and overshooting: with 0.3: 12 it rises to 15.67 at 0.73 before it comes back to 15 (a natural cubic spline
  through the points: 15.38; a parabola: 16.07). Surfcore's Catmull-Rom law never overshoots (14.38 there).
- Not reached exactly at the inner points: 11.991 at 0.5 and 11.998 at 0.3; the ends are exact (5 and 15).
- Closest simple laws: a natural cubic spline (0.03 mm for 0.5: 12, 0.32 mm for 0.3: 12); a cubic spline with the two end
  slopes fitted leaves 0.07 mm, a C1 Hermite with all three slopes fitted 0.03 mm. The rule is not found yet.

## Other angles (2026-12-22, over the API): the size is a radius
Walls through the floor's line x = 700 at 60 and 120 degrees to the floor (vf_wall60 / vf_wall120: direction (-0.5, 0, 0.866)
and (0.5, 0, 0.866), from -50 to 100 mm along it), radius 5, Trim Off, the API's default section (Tangent, Form Factor 1.0):
- 60 degrees: floor contact 8.660 mm from the corner (5 cot 30), first row (691.339746, 0) (693.533593, 0) (695.556316, 1.203241)
  (696.736121, 3.246723) (696.766796, 5.600073) (695.669873, 7.5) (x, z mm).
- 120 degrees: contact 2.887 mm (5 tan 30), first row (697.113249, 0) (698.17252, 0) (699.213071, 0.280514) (700.150532, 0.821758)
  (700.91374, 1.582644) (701.443376, 2.5).
- Variable Fillets on and off give the same CVs, so the variable size is the radius (not a tangent offset, although the
  control window calls it "Default Tangent Offset" for this section).
Surfcore: its Variable fillet (default section G1 Circular) and the constant G1 Circular give these CVs exactly (all digits
printed); its constant G1 Tangent at Form Factor 1.0 is up to 0.006 mm off them (contacts 691.333344 and 697.113218).

## Every section, Center Radius, Arc (Chord), Build Theoretical (2026-12-23, over the API)
Data: `fillet_variable_sections_2027.json` (its note says how each case was made). A wall that leans from -20 to +20 degrees along y 0 .. 300 on a
flat floor (T) and on a floor curved both ways (K, degree 2 x 3); corner 62 to 101 degrees. API defaults kept unless said: Lead and Bias of the K_radius
cases have Knee Ratio 0.5, those of K_Theo 1.0.
- **Variable Fillets on without radius points = Variable Fillets off**: the same CVs (0.0 mm) in all 47 cases compared. So the constant
  sections' data stands for the variable ones of one radius. Further points with other sections than Tangent were not recorded.
- **Center Radius holds at every station**: on K with G2 Curvature the section's middle radius is 5.000 +- 0.007 mm all along (the noise of Alias' fit)
  while the ball goes from 14.4 to 12.1 mm. Surfcore took one ball for the whole fillet: 1.94 mm off. Now 0.022 mm.
- **Build Theoretical takes every Section Type**, and draws between its contacts the section that Construction Type Radius draws, in the frame of the
  two tangent lines there (G1 Tangent and G1 Circular: Arc (Chord)'s). G2, G3, Side 1, Lead, Bias, Chamfer: within 0.013 mm on K (all of it at the
  contacts, as with the G1 sections), 0.0005 mm at T's ends.
- **Curvature-Arc on curved inputs**: the flat rule with the curved G2 section's own middle radius. In a corner that has no arc (here below about 95
  degrees at Form Factor 0.5) P3 stands where the curvature at t = 0.4 is largest; the correction for the curved floor used to run away along that flat maximum
  (0.36 mm). Now 0.04 mm but for the stretch about 94 degrees, 0.25 mm: there the rule's P3 turns sharply and Alias' 4 spans round it off (its ratio of
  curvatures runs 0.945, 0.972, 0.993, 1.002 where the rule has a corner). Surfcore follows the rule with 22 CV rows, Alias has 9.
- CV rows along: the chamfer took 29 (Alias 9): a straight section cannot follow a cut that runs obliquely over the stations, whatever the spans; only its contact
  lines are measured now (8 or 9 rows). Center Radius with G2 on K took 22: stations beyond the end, where the ball had rolled off the wall. Now 8.
- Left: Bias under Construction Type Radius on K is 0.019 mm off across the middle (0.006 at the contacts), not explained; Lead there takes
  29 rows with Variable on (its edge angle stays at 0.105 degrees with fewer, over the 0.1 asked for), 9 with it off.
