# Curve Fillet, Alias 2027.1 (2026-12-26)

Recorded over its control window (posted messages), CVs over the API: curve_fillet_2027.json, two curves of degree 3, 31 cases.

Rule: the section of Surface Fillet between the extrusions of the two curves along the plane's normal (curvefillet.py, history rule "ALIAS2027").
- Specify: Tangent Offset, Center Radius (default), Both. G0 Chamfer and G1 Circular take the Tangent Offset (default 10 mm), not a radius.
- Center Radius is the smallest radius of curvature of the section, not the one in its middle.
- Chamfer: a straight line of degree 5 (6 CVs). Form Factor works with G1 Tangent, G2 and G3.
- Curvature Side with G3 Curvature: the side that is not matched counts as straight (curvature 0) but keeps the curve's change of curvature.

25 of 31 cases with every CV within 0.0005 mm; before up to 5.15 mm (Form Factor on G1 Tangent was ignored: 3.1; G2 0.22 to 5.15; G3 0.63 to 2.5).
Not matched: G2 Curvature/Arc 0.04 to 0.18 mm; Explicit Control degree 6 / 7 with G2 0.15 / 0.13 mm (rule not found).
Not built: Lead-In (section Curvature/Arc), Auto Adjust Sliders. Also in Alias' window: Trim Type Keep Originals / Automatic / Off, Fillet
Plane Automatic / Specify (not compared here).

## Hard inputs and curves in space (2026-12-27)

curve_fillet_space_2027.json, 49 fillets: uneven spans, degrees 2 to 5, a rational arc, a tilted plane, sharp and wide angles, both orders of
the picks (c*, d2, d3), and curves that do not lie in one plane (d1, d5, e1, e2). Fillet Plane Automatic, Trim Type Off.

Curves in one plane: 20 fillets were right already (every CV within 0.005 mm; the order of the picks does not matter).

Curves in space (history key "space": "ALIAS2027"; before 0.06 to 5.6 mm off, now below 0.1; 17 of 27 within 0.005):
- The fillet's plane has the normal n = tangent a x tangent b at the two contacts, found together with them (not the best plane of the curves).
  Seen along n the two curves are filleted as in a plane: the sizes hold there.
- Along n: with g the distance of the two tangent lines, the first half of the CVs lies at -g/2 and the second at +g/2. G1 Tangent and
  G1 Circular: the cubic -1 -1 1 1 raised to the degree (the CVs in the middle times 0.9968 with Form Factor 1, 0.990 with 0.9, 0.939 with 0.55).
  Chamfer: a straight line between the contacts.
- G2 and G3: the CVs next to the contacts also take the curve's own curvature out of the plane (m / (m - 1) times arm^2 times the curvature's part
  along n, degree m), so that the fillet has the curves' curvature in space.
Not matched: with G2 and G3 the contacts are 0.01 to 0.09 mm away along the curves where the curves are twisted most (d1, e2); G2 Curvature/Arc:
the two CVs in the middle up to 1.1 mm (rule not known).
Fillets of curves with a gap between them fail in Alias ("Curve fillet failed.").
