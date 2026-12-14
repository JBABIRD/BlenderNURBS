# Panel Gap: observed in Alias 2027.0.1 (2026-11-11)

Palette: Surfaces > Rolled Edge > Panel Gap. Tool clip: "Panel Gap uses the same techniques as the
Fillet-Flange tool to create surfaces either side of a specified gap. Input surfaces and surface curves
must be tangent continuous. A gap can be created to split one set of surfaces, or to create a gap
between two separate sets of surfaces."

Prompts: "Select primary surface curves, then click \"Accept\"" -> "Modify parameters, or select adjacent
surfaces, then click Build." Clicking a plain surface (to get an isoparm) picks nothing: the tool needs
curves on surface. Made here with Line (typed points (1600,-1520,5) and (1600,-1280,5)) and Project
(Surface Edit > Project: pick the plate, Go, pick the line, Go; default vector (0,0,-1)): "Curve on
Surface". A blue arrow at the curve points to -x (n x t for the plate's normal +z and the curve's
direction +y).

Test: `70_panel_gap_plate.igs` (flat 200 x 200 mm bicubic plate, here at x 1500..1700, y -1500..-1300),
curve on surface along x = 1600, Panel Gap with the defaults, Build: `panelgap`, 4 surfaces, degree 5,
spans 1 x 1; bounding box of all four (relative to the plate) (87.5641, 0, 0) .. (107.4359, 200, 17.4359).
So: Center Gap off puts one wall ON the curve (x = 100; its fillet contact at 100 + 7.4359) and the
other wall 5 mm to the arrow's side (x = 95; contact at 95 - 7.4359 = 87.5641); the flanges go along
the surface normal (+z) to 7.4359 + 10 = 17.4359.

Surfcore before v0.70.0: centred gap (walls at 97.5 / 102.5), flanges against the normal (z down to
-17.4359). v0.70.0 follows Alias: Center Gap (off), Gap Flip, flanges along the normal; the box is
identical to Alias' (smoke test "Panel Gap on a flat plate as Alias").

# Alias 2027.1 (2026-12-14): section types, sweeps, lengths, Center Line

Panel Gap Control: Fillets-Flanges (Flip surface side, Flip gap side, Gap Position Center Line / Primary Side
(default), Variable geometry, Gap distance 5, Closeout Flanges; Primary / Secondary Section Type G1 Circular (Radius
10) / G1 Tangent (default) / G2 Curvature, each with Specify Tangent offset / Center radius (default) / Both, Center
radius 5, Form factor 0.5; Explicit control), Primary Flange and Secondary Flange (Type Sweep angle (default) /
Parting line, Sweep angle 90, Create flange on, Length 10), Fillet-Flange Range, Evaluation, Surface Structure,
Control options.

Test: plate x 0 .. 80, y -310 .. -390, z 0 (bicubic, normal -z), curve on surface x = 40 running -y (arrow -x = n x
t); built with Build, then each option changed and Update. Primary = the +x side, secondary = the -x side. Each piece
6 CVs across (degree 5), 1 span. First fillet CV and flange end (x, z):

case | primary fillet / flange end | secondary fillet / flange end
--- | --- | ---
defaults (G1 Tangent both) | 47.43594 / (40, -17.43594) | 27.56406 / (35, -17.43594)
primary G1 Circular r 10 | 50 / (40, -20) | 27.56406 / (35, -17.43594)
+ secondary G2 Curvature | 50 / (40, -20) | 22.297234 / (35, -22.702766)
+ secondary sweep 60 | 50 / (40, -20) | 20.072316 / (35, -14.392005)
+ secondary length 20 | 50 / (40, -20) | 16.061036 / (35.98872, -23.052259)
+ primary sweep 60 | 50 / (36.339746, -13.660254) | 16.061036 / (35.98872, -23.052259)
+ secondary sweep 90 | 50 / (36.339746, -13.660254) | 18.63698 / (31.339746, -32.702766)
+ primary length 1 | 50 / (40.839746, -5.866025) | 23.684591 / (36.387357, -32.702766)
primary length 7 | 50 / (37.839746, -11.062178) | 20.308407 / (33.011173, -32.702766)
primary length 5 | 50 / (38.839746, -9.330127) | 21.183735 / (33.886502, -32.702766)
Center Line, primary length 1 | 51.637576 / (42.477322, -5.866025) | 25.322167 / (38.024933, -32.702766)
primary L5, secondary sweep 120, L10 | 50 / (38.839746, -9.330127) | 15.16673 / (22.892002, -30.70107)

Rules found:
- The sections are Fillet Flange's (G1 Circular arc, G1 Tangent / G2 Curvature shapes; full CVs identical).
- The primary's contact stays where a 90-degree section's corner lies on the curve (curve + its 90-degree contact
  distance: 50 for G1 Circular r 10, 47.436 for G1 Tangent), whatever its sweep or length (no shift to the wall).
- The secondary is moved across until a clearance between the two sections equals the gap. The true minimum distance
  does not fit (4.749 / 4.985 / 4.832 mm for lengths 1 / 5 / 7). What fits all eleven results within 1e-5 mm: each
  fillet only at its Bezier parameters 0, 0.1, 0.3, 0.5, 0.7, 0.9, 1 (the ends optional), measured to the other
  section (fillet curve and flange segment), and the flanges as segments. The binding pairs: the primary flange's end
  to the secondary fillet at t = 0.7 (length 1, sweep 120) or 0.9 (lengths 5, 7), or a flange end to the other
  flange.
- Center Line: both sections move together so that the middle of that closest pair lies on the curve (x 40.0000).
- Specify, Variable geometry, Fillet-Flange Range, Parting line, Explicit control: not tried.
All options were set back to the defaults (the default build read again) and the test objects deleted.

Surfcore v0.333.0: these rules (panelgap.panel_gap with per-side sections from fflange.Section, clearance()); the
twelve cases within 2e-6 mm, eight in the smoke test.

## Specify and Fillet-Flange Range (Alias 2027.1, 2026-12-14)

Plate x 0 .. 80, y -310 .. -390, z 0 (as above), curve x = 40, gap 5, Primary Side, both sides 90 degrees, flanges
10 mm. Section CVs (x, z) of each fillet at y = -310:

case | primary fillet | secondary fillet
--- | --- | ---
primary Specify Tangent offset 10 (G1 Tangent, form 0.5) | (50, 0) (45.818075, 0) (42.811427, -1.264013) (41.264013, -2.811427) (40, -5.818075) (40, -10) | (27.564058, 0) (30.673713, 0) (32.909439, -0.939913) (34.060087, -2.090561) (35, -4.326287) (35, -7.435942)
primary Both, offset 10, center radius 5 | (50, 0) (45.146717, 0) (42.198942, -1.239263) (41.239263, -2.198942) (40, -5.146717) (40, -10) | as above
primary Both 8 / 3 | (48, 0) (43.630035, 0) (41.31455, -0.973444) (40.973444, -1.31455) (40, -3.630035) (40, -8) | as above
primary G2 Curvature, Both 8 / 3 | (48, 0) (44.098486, 0) (41.25811, 0) (40, -1.25811) (40, -4.098486) (40, -8) | as above
+ secondary Both 6 / 4 | as above | (29, 0) (31.521165, 0) (33.3241, -0.757965) (34.242035, -1.6759) (35, -3.478835) (35, -6)
primary default, Modify primary range 0.2 .. 0.7 | (47.435942, 0) .. (40, -7.435942), rows y -326 .. -366 | y -310 .. -390

Rules: Specify Tangent offset scales the form factor's section to the given contact distance (Tangent offset 10 is
the Center radius 5 section times 10 / 7.435942). Both fixes the contact distance and solves the form factor so that
the radius in the middle of the section is the Center radius (Form factor disappears from the window). The Radius
(G1 Circular) and Tangent offset fields are one value (prefs primary_radius / secondary_radius, 1.0 cm). The
secondary is still placed by the clearance (with walls parallel the flanges set it: its wall stays at x = 35).
Modify range: start / end are fractions of the curve's length (as Tube Flange); the other side keeps its full length.
The fields appear under Fillet-Flange Range (Modify primary range, Primary start / end, Modify secondary range, ...).

Options restored afterwards (Specify Center radius, Radius / Tangent offset 10, Center radius 5, ranges 0 .. 1 and
off; Trim Type, which a mouse-wheel scroll over the window had changed to Curves on Surface, back to Automatic);
the test objects deleted.

Surfcore v0.335.0: fflange.Section(specify=...), panelgap sides' specify and range; the six cases within 1e-5 mm
(smoke test).

