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

## Curvature Side 1 / Side 2 (2026-12-05)

Test parts exported from Surfcore (alias_check/roundtrip/symedge.igs, symcurv.igs, symcurv2.igs), the tangent
line being the first surface's natural edge (Alias accepts an edge: pick it, Accept, pick the wall, Accept, Build;
the Accept button is at the bottom right of the view). Section CVs read with Pick > CV in the Right view (the
fillet's u runs along the line, v across; v0 = the contact on the first surface).

- Flat floor x 3500..3693 (edge = line), flat wall x = 3700: Side 1 gave the same section as Both sides (the
  Form Factor 0.5 row above). Flat surfaces leave nothing to match.
- Floor curved gently (quadratic, R about 930 mm at the edge, symcurv.igs): Side 1 looked like the flat case
  at pixel level (the lift would be about 0.01 mm).
- symcurv2.igs corner A: floor = quadratic x 4683 -> 4693, z 2.5, 0, 0 (tangent horizontal at the edge, curvature
  0.05 /mm there, bending up toward the fillet side); flat wall x = 4700. **Side 1**, G2, Form Factor 0.5:
  v0 (4693, 0) v1 (4696.2236, 0) v2 (4698.5527, 0.6495) v3 (4700, 1.3586) v4 (4700, 3.7763) v5 (4700, 7).
  The third CV left the floor's tangent line by 0.6495 = 5/4 * 0.05 * a^2 with a = 3.2236 (the first arm,
  both sides); the second arm kept its length 0.75 a (turned about v1), the arm across the corner is 0.5 a,
  and a solves that (a = 3.2237 by the rule; planar a = 3.3277). All four CVs within 0.0002 mm of that rule.
- symcurv2.igs corner B: flat floor x 5500..5693, wall = quadratic in z (x 5700, 5700, 5690 at z -50, 25, 100;
  curvature 0.00089 /mm at the contact). **Side 2**: v0 (5693, 0) v1 (5695.7930, 0) v2 (5697.8867, 0)
  v3 (5698.8452, 1.0156) v4 (5698.7500, 3.1079) v5 (5698.6113, 5.8971); bounding box (5693, 0, 0) ..
  (5698.8452, 300, 5.8971). v3 lies 0.009 mm off the wall's tangent line, toward the wall's curvature, as the
  same rule gives for the wall (Side 2 = the second surface). The contact on the curved wall (5698.6113,
  5.8971) is the circle's, as Surfcore computes it.

Surfcore v0.139.0 (symfillet.section_cvs with the surfaces' curvature vectors; Curvature option): corner A
Side 1 within 0.0003 mm, corner B Side 2 within 0.0004 mm (smoke test "Symmetric Fillet Curvature as
Alias"). Not measured: Both sides and Side 1 on corner B, Side 2 on corner A (Surfcore: the unmatched side
keeps its CVs on the tangent line). G3 with curvature: measured 2026-12-27, at the end.

## G1 Circular (Alias 2027.1, 2026-12-14)

Test: floor x 0 .. 80, y -310 .. -390, z 0 (normal +z); tangent line x = 53 (curve on surface, projected); wall
through x = 60, z = 0, at 120 degrees to the floor (leg (0.5, 0, 0.866)), at 90 degrees (vertical; picked edge-on in
the top view) and at 60 degrees (leaning over the floor, leg (-0.5, 0, 0.866)), i.e. turns of 60, 90 and 120
degrees; contacts 7 mm from the corner. Symmetric Fillet with Section Type G1 circular (the Curvature option goes,
Form Factor stays). One surface, degree 5 x 5, 1 x 1 spans. Section CVs (x, z) at y = -310:

turn, Form Factor | CVs
--- | ---
60, 1.0 | (53, 0) (55.568596, 0) (58.091798, 0.68021) (60.365022, 1.992656) (62.215702, 3.837708) (63.5, 6.062178)
60, 0.5 | (53, 0) (56.261249, 0) (58.663959, 0.647727) (60.107072, 1.480909) (61.869376, 3.237854) (63.5, 6.062178)
60, 0.25 | (53, 0) (56.769493, 0) (59.083791, 0.623893) (59.917797, 1.105407) (61.615253, 2.797701) (63.5, 6.062178)
60, 1.5 | (53, 0) (55.118624, 0) (57.720102, 0.701312) (60.532595, 2.325105) (62.440688, 4.227396) (63.5, 6.062178)
90, 1.0 | (53, 0) (55.256846, 0) (57.420296, 0.909528) (59.090472, 2.579704) (60, 4.743154) (60, 7)
120, 1.0 | (53, 0) (54.773265, 0) (56.408213, 0.972568) (57.361838, 2.624295) (57.386633, 4.526485) (56.5, 6.062178)
120, 0.5 | (53, 0) (55.379535, 0) (57.024982, 0.978813) (57.664814, 2.087035) (57.689768, 4.00144) (56.5, 6.062178)

Rules found:
- Form Factor 1 is a degree-5 circle: curvature exactly 1/r at both ends (the third CV 5/4 a^2 / r off the tangent
  line), the middle point on the circle (all three turns within 4e-7 mm once the end arm a is taken from Alias). It is
  neither Fillet Flange's arc (end arm r T / 5), nor the minimax fit (radial or curvature), nor a least-squares fit at
  equal angles, nor a raised quartic or the rational quadratic with its weights dropped. a / (r T / 5) = 1.011529 /
  1.026252 / 1.047485 at T = 60 / 90 / 120 degrees; 1 + c2 T^2 + c4 T^4 + c6 T^6 through them gives c2 = 0.0104168
  (= 1/96 to 2e-7), c4 = 8.66e-5, c6 = 1.47e-6 (close to (T/4) / sin(T/4), which is 0.0002 mm off at 90 degrees).
- Another Form Factor f keeps the f = 1 control polygon's directions and scales its arms by 1, (1 + f) / 2, f,
  (1 + f) / 2, 1 (the G2 section's factors), the polygon then scaled to close: within 9e-7 mm at f 0.25, 0.5, 1.5 (60
  degrees) and 0.5 (120 degrees, not used for the fit). So f = 0.5 (the default) is not circular (0.30 mm off the
  circle at 60 degrees).
Options restored (G2 curvature, Both sides, Form Factor 0.5); the test objects deleted.

Surfcore v0.334.0: symfillet.g1_circular_cvs (these rules, the end arm from the fitted polynomial); the seven sections
within 1e-6 mm (smoke test). Before, Surfcore fitted the exact arc and ignored the Form Factor for G1 Circular.

## Modify range and Explicit Control (Alias 2027.1, 2026-12-14)

Floor x 0 .. 80, y -310 .. -390 (normal -z), vertical wall x = 60, tangent line x = 53 (curve on surface), G2
curvature, Form Factor 0.5. The fillet: degree 5 x 5, 1 x 1 spans, section CVs (x, z) (53, 0) (56.327703, 0)
(58.823479, 0) (60, -1.176521) (60, -3.672297) (60, -7), rows y -310 .. -390.

- Flow Control > Modify range, Start 0.2, End 0.7: the same section, rows y -326 .. -366 (fractions of the line's
  length).
- Explicit Control: (Length) U Degree 5, (Section) V Degree 5, Maximum Spans 100 (defaults).
  - V Degree 7: (53, 0) (55.289131, 0) (57.196741, 0) (58.606662, -0.584008) (59.415992, -1.393338) (60, -2.803259)
    (60, -4.710869) (60, -7): arms 1, 5/6, 2/3, 1/2, 2/3, 5/6, 1 (times a), the inner arms at 22.5, 45, 67.5 degrees.
  - V Degree 6: (53, 0) (55.875744, 0) (58.032552, 0) (59.273229, -0.726771) (60, -1.967448) (60, -4.124256)
    (60, -7): arms 1, 3/4, 1/2, 1/2, 3/4, 1, the inner arms at 30.36 and 59.64 degrees (not 30 / 60; rule not found).
  - V Degree 4: the field goes back to 5 (G2's least degree).
Rule (degrees 5 and 7 exact): arm k = a (1 + (f - 1) min(k, n - 1 - k) / floor((n - 1) / 2)); two arms on each
tangent line, the others turning by equal angles; a closes the polygon.
Options restored (Explicit Control off, degree 5, Modify range off 0 .. 1); the test objects deleted.

Surfcore v0.335.0: symfillet.section_cvs_n, symmetric_fillet_line(rng=, explicit=); smoke tests.

## 2026-12-26: section types and V Degree over the control window

The V Degree field takes 3 to 6 with G1, 5 to 7 with G2; G3 has no field. "G1 circular" takes the Form Factor: its section is Surface Fillet's
G1 Tangent (V 3, 4, 5, 6 exact). G2 with V 6 exact. Surfcore raised the
degree-5 section to every other degree before (V 3 and 4 were built as 5).

## Curved surfaces, G3 with curvature, where the fillet ends (2027.1, 2026-12-27, symmetric_fillet_curved_2027.json: 7 fillets)

A curved plate's edge as the tangent line, a curved wall leaning 27 to 31 degrees; Section Type, Curvature and Form Factor varied. Degree 5 x 5 (G3 5 x 7).
- G1 Circular, G2 Curvature with both sides, Side 1, Side 2: the sections as above, end rows within 0.0006 mm without any change.
- **Where it ends**: at the place where the ball's contact reaches the second surface's border (here 1.53 mm after the edge's start; the fillet's own knots still count the edge's length).
  Surfcore ran on past the wall to the end of the line.
- **G3 Curvature takes the surfaces' curvature too** (Curvature Side 1 / 2 as for G2): the arms keep their lengths a (1, (2 + f) / 3, (1 + 2 f) / 3), f across; the third CV
  leaves the tangent line by 7/6 k a^2; the fourth so that the curvature changes along the section as the surface's does (the plane cut through the normal).
  Found on s4; s5 (Form Factor 0.8, Side 2) and s6 (1.2, Side 1), other plates, were recorded afterwards.

largest distance of the end rows' CVs, mm | before | now
--- | --- | ---
s0 to s3 (G1, G2) | 1.70 | 0.0006
s4 (G3) | 1.70, other end 0.053 | 0.0016
s5 (G3, 0.8, Side 2) | 0.072 | 0.0012
s6 (G3, 1.2, Side 1) | 0.185 | 0.0011

The whole surfaces lie within 0.0097 mm of Alias'. Open: Alias' spans (2 or 3 where Surfcore needs 1); the last 0.0016 mm of the fourth CV; a second surface with a trim edge at that place, the
line's surface ending first, chains over several walls (built with the same rule, not recorded). History keys `"touch": "B"`, `"g3": true`; older histories keep their shape.
