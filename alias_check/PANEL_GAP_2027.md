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

## Curved panels, curved lines, Closeout Flanges (Alias 2027.1, 2026-12-27)

`panel_gap_closeout_2027.json`: five plates of about 160 x 100 mm (degree 2 x 3, two spans), the picked curve is the plate's isoparametric line u = 0.5; gap 5, Center radius 5, both sweeps
90 degrees, flanges 10 mm, Closeout Flanges on; all five surfaces with their knots and CVs. 0: flat, straight line. 1: flat, curved line. 2: curved plate, straight line. 3: strongly curved plate,
S-shaped line, G1 Tangent. 4: the same with G1 Circular (radius 10) and G2 Curvature.

Read from the CVs:

- **The section turns from the panel's normal at its own contact**, not from the normal at the curve. So the walls are not parallel on a curved panel (case 2: 0.0092 and 0.0161 off the normal at the curve).
- **What stands over the curve is the end of the 90-degree section** (the fillet's last row; case 2: within 0.005 mm of the curve's plane), not the corner of tangent plane and wall (0.07 mm beside it).
  The secondary's stands 5 mm beside it. On a flat panel the two are the same.
- **Past the curve's ends the line goes on with its curvature**, not straight: case 1, the secondary's far corner at y 103.357; a straight line gives 103.053, the curvature at the end 103.338.
- **Closeout**: 3 x 1, chord between the far edges of both flanges *at the same station of the line*, only over the stretch both flanges cover. Even in the station; a span further off than 0.01 mm is
  halved: 1, 4, 8 spans in cases 0 to 2, there also Alias' CVs to 0.019 mm when fitted to Alias' own flanges. In cases 3 and 4 Alias halved other spans than this rule does (8 and 9 spans,
  not even): what it measures there was not found. Closeout Flanges only counts when it is on before Build; switched on afterwards with Update nothing was added.

Surfcore (history keys `"smooth": true`, `"closeout": "ALIAS2027"`; histories without them keep their shape), largest distance from Alias' surfaces in mm, without the outer 8 % at both ends:

case | fillets | flanges | closeout | before: fillets | flanges | closeout
--- | --- | --- | --- | --- | --- | ---
0 | 0 | 0 | 0 | 0 | 0 | 0
1 | 0.010 / 0.014 | 0.010 / 0.014 | 0.013 | 0.009 / 0.013 | 0.010 / 0.013 | 0.013
2 | 0.007 / 0.005 | 0.007 / 0.005 | 0.007 | 0.077 / 0.133 | 0.110 / 0.176 | 0.003
3 | 0.023 / 0.024 | 0.024 / 0.024 | 0.014 | 0.205 / 0.461 | 0.288 / 0.676 | 0.018
4 | 0.034 / 0.040 | 0.035 / 0.041 | 0.021 | 0.381 / 0.749 | 0.396 / 1.672 | 0.680

Spans along: Surfcore 1 to 4 where Alias has 2 to 4 (before 7 to 18). The outer corners lie up to 0.10 mm (cases 1, 2), 0.19 mm (case 3) and 0.41 mm (case 4) from Alias'.
Not changed and not compared: tooled gaps and the sharp-edge gap: these keep the rule from before.

## Chain Select (Alias 2027.1, 2026-12-28)

`panel_gap_chain_2027.json`: default options, one click on the first curve. 0: flat panel, three curves on surface; 1: curved panel, the same three; 2: one line over three curved panels.
`panel_gap_angles_2027.json`: the panels of case 2, a line at 80, 60 and 45 degrees to the borders.

- One piece per curve and side; neighbours share their end row and are tangent; the knots run on along the run.
- **A side is cut twice at every border: where the line crosses it and where the side's own contact line does.** So at 15 of the 16 joints and sides recorded. The one exception is the primary side
  at the second border of case 2: one cut, 0.07 mm before the place where the contact crosses, none where the line does. It is no tolerance on how near the two cuts are: there they would be 0.55 mm
  apart, and at the first border of the same run Alias cuts twice 0.42 mm apart. Surfcore cuts twice there too.
- **Spans at a joint.** Where the panels' curvature jumps at a border the directions along the run differ on its two sides (by 0.2 to 1.4 degrees here), and the shared direction bends both pieces'
  ends. Alias adds no spans for that: the spans are those a piece needs with its own directions at the ends (51 of the 52 fillet pieces of the six runs; with the shared directions 41). The one left is
  the first secondary piece of case 0: 2 spans in Alias, 1 here.
- The rules of the single curve hold along a run (section, curvature past the ends, 0.01 mm for the spans).

Surfcore (history keys `"smooth": true`, `"borders"`: where a member's piece is cut, so that the number of pieces stays; runs without them keep their shape). Largest distance both ways over the
whole surfaces in mm (primary fillet / flange, secondary fillet / flange), spans per piece:

case | now | spans now | spans in Alias | before | spans before
--- | --- | --- | --- | --- | ---
0 | 0.012 / 0.011, 0.010 / 0.010 | 1 2 1, 1 2 1 | 1 2 1, 2 2 1 | 0.158 / 0.158, 0.470 / 0.470 | 7 4 10, 9 6 16
1 | 0.011 / 0.010, 0.028 / 0.016 | 1 2 1, 1 2 1 | 1 2 1, 1 2 1 | 0.152 / 0.243, 0.438 / 0.613 | 7 3 11, 9 7 15
2 | 0.020 / 0.020, 0.018 / 0.019 | 1 each | 1 each | 0.180 / 0.242, 0.290 / 0.425 | 5 1 1, 2 1 5
80 degrees | 0.032 / 0.032, 0.037 / 0.038 | 1 each | 1 each | |
60 degrees | 0.089 / 0.089, 0.088 / 0.092 | 1 each | 1 each | |
45 degrees | 0.101 / 0.102, 0.104 / 0.107 | 1 each | 1 each | |

The turned lines: the distance is all at the first border (y 60), where the panels' curvature jumps, and fades out over half a piece. At the second border (no jump) it is 0.002 on the primary fillet,
0.009 on the secondary. Alias' own contact cuts at the first border are not quite on it either (y 59.981 to 59.999). Distance from Surfcore's cuts to Alias', over the whole section, in mm (two cuts
each, in the order of the run):

line | first border, primary | secondary | second border, primary | secondary
--- | --- | --- | --- | ---
80 degrees | 0.054, 0.029 | 0.036, 0.038 | 0.004, 0.002 | 0.009, 0.009
60 degrees | 0.142, 0.059 | 0.061, 0.090 | 0.014, 0.007 | 0.010, 0.009
45 degrees | 0.109, 0.094 | 0.057, 0.117 | 0.105, 0.052 | 0.012, 0.033

(The 0.105 is a shift along the run: the surfaces lie on each other there.) How Alias spreads the jump was not found. Surfcore's pieces are up to 0.034 mm from the exact sections at such a border;
with 2 to 4 spans it was 0.01, and as far from Alias.

Joints: gap 0, tangent planes within 1e-10 degrees (Alias 0.004 degrees on one panel, 0.09 over panels). The five single lines of `panel_gap_closeout_2027.json` picked as two halves give Alias'
surfaces within 0.02 mm, 0.06 on the two strongly bent ones, closeout too (before up to 1.7 mm, closeout 8.8 mm). Closeout Flanges, Surface Type Single surface and other sections along a run
were not recorded.


