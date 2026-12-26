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
