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
