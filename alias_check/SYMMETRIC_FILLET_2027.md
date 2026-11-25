# Symmetric Fillet: observed in Alias 2027.0.1 (2026-11-11)

Palette: Surfaces > Multi-Surface Fillet > Symmetric Fillet. Tool clip: "Creates a blend defined by one
edge (tangent line) on a surface set. A tangent or curvature fillet surface(s) is built to match to a
second surface set, and optionally the input surfaces are trimmed." Help (Autodesk, 2027): first set =
surface curves used as the tangent line (edges, trim edges, curves on surface or isoparms, G1 chained);
second set = the surfaces to match; a blue arrow shows the side (Flip Fillet). Section types G1
Circular, G2 Curvature, G3 Curvature (V degree 5 for G2, 7 for G3); Curvature Side 1 / Side 2 / Both;
Form Factor 0.1..2.0 = ratio of the innermost to the outermost CV arm across.

Symmetric Fillet Control (defaults, seen): Section Type G2 curvature, Curvature Both sides, Form
Factor 0.5, Flip Fillet off, Explicit Control off; Flow Control Start Default, Interior Edge align, End
Default, Modify range off; Surface Type Multiple surfaces, Bezier off, Short Edge Tolerance 0.001.
Option file: degree 5 x 5, trim type 2. Prompt: "Select surface curves on first set of surfaces, then
click Accept."

So Alias' Symmetric Fillet is NOT a fillet against a mirror image (what Surfcore built in v0.35.0).
Surfcore v0.73.0 builds it from a tangent line (curve on surface) and a second surface: at every station
the circle tangent to the first surface at the line and tangent to the second gives the second contact
(the two contacts are equidistant from the corner); G1 Circular = that arc, G2 Curvature = a degree 5
section with the 2nd/3rd CVs on the tangent lines (Form Factor = inner / outer arm). On a 90 degree
corner with the line 7 mm from the wall: contact 7 mm up the wall, 5 x 5, 1 x 1 spans, both trimmed.
No Alias result was built for comparison (the test file 80_symmetric_fillet_roof.igs was imported, but
it needs a tangent line, which was not made).

## Alias results (2026-11-12)

Test parts (exported from Surfcore, `roundtrip/symcorner.igs`, `symcorner3.igs`, `symcornerD.igs`): floor
z = 0, x 500..800, 300 mm long in y, normal +z; wall through the line x = 700, z = 0, z -50..100 (90
degrees) or slanted 120 degrees to the floor (leg direction (0.5, 0, 0.866)). Tangent line: a line
(693, y0 - 20, 5) .. (693, y1 + 20, 5) projected along Z onto the floor (Surface Edit > Project; a degree
1 curve on surface). Symmetric Fillet: pick the curve on surface, Accept, pick the wall, Accept (a blue
arrow appears on the line), Build. Every result: one surface, degree 5 x 5 (G3: 5 x 7), spans 1 x 1,
weights 1; both inputs trimmed (floor ends at the line, wall starts at the fillet's edge, its part on
the other side of the floor gone too).

case | box | section CVs (y = y0)
--- | --- | ---
90 deg, G2, Form Factor 0.5 (defaults) | (693, 0, 0) .. (700, 300, 7) | floor x 698.8235, wall z 1.1765, 3.6723
90 deg, G2, Form Factor 1.0 | (693, 800, 0) .. (700, 1100, 7) | floor x 695.5858, 698.1715
90 deg, G3, Form Factor 0.5 | (693, 0, 0) .. (700, 300, 7) | floor x 695.4531, 697.4973, 699.1327
120 deg, G2, Form Factor 0.5 | (693, 400, 0) .. (703.5, 700, 6.0622) | floor x 696.4337, 699.0088
90 deg, G2 0.5, floor normal -z | (693, 1200, -7) .. (700, 1500, 0) | (blue arrow pointed down)

Rule behind these numbers (fits all of them within 0.0001 mm): the contacts are d = 7 from the corner
on both tangent lines; m CVs follow each contact on its tangent line (m = 2 for degree 5, 3 for degree
7); the arms shrink linearly from the contact inward, from 1 to the Form Factor f, the last arm being
the one across the corner between the two innermost CVs: arm_i = a (1 + (f - 1) i / m), i = 0 .. m.
In units of d the leg arms plus the innermost CV's distance to the corner fill the leg:
arm_0 + .. + arm_(m-1) + arm_m / |e_a - e_b| = 1, where e_a, e_b are the unit tangent-line directions
toward the corner (|e_a - e_b| = 2 sin(angle / 2), sqrt 2 at 90 degrees); this fixes a.
E.g. 90 degrees, f = 0.5: arms 3.3277, 2.4958 on the leg, 1.6638 across (= 0.5 x 3.3277).

Side: the fillet lies on the side of the first surface's normal (the blue arrow); with the floor's
normal down Alias built it below the floor although the wall's larger part was above. Flip Fillet: the
other side (not built).

Surfcore v0.88.0: `symfillet.section_cvs` builds this section; the side follows the first surface's
normal. Smoke tests "Symmetric Fillet section CVs as Alias" (the four CV rows, within 0.0002 mm) and
"Symmetric Fillet side as Alias". Not compared: G1 Circular, Curvature Side 1 / 2, the flow options, the
fillet on curved surfaces, Alias' trim of the reversed-normal case.
