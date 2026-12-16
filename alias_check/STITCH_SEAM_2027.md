# Stitch And Seam: observed in Alias 2027.0.1 (2026-12-05)

Palette: Surfaces > Stitch And Seam. Tool clip: "Automates the creation of seams and stitching."
Help page (Surfaces palette, "Stitch and Seam Surface"): a curve on surface defines the seam line;
pick the curves on surface, Accept (or Add Primary to add neighbouring surfaces when the curve runs
near the surface edge), set the options in the Stitch and Seam Control window, Build. Seam types:
French, Deck ("similar to a flat fell seam"), Join (no top-stitching), Baseball, None ("stitch with
no seam"). Groove only for French, Create Stitch only for French and Baseball. Flip Seam Side: for
Deck, which side the seam is on. Start / End (flow): Default (end edges perpendicular to the curve),
Extend (extended to the surface edges, still perpendicular), Connect (meet the surface edges exactly),
Edge Align. Modify Range: Start / End sliders (0 / 1 = whole curve) and arrows on the curve.
Bulge: one side only -> "a Bulge Size of 0.0100 is applied to the other". Stitch Tautness: "as
tautness increases, the stitch profile becomes flatter and more elliptical". Quick Stitch: fewer
spans. Trim Stitches: trim the stitches where they meet the seam surfaces; Trim Seams: the reverse.
Add Jitter / Stitch Jitter: random variation of the stitch angles. "Seam Offset, Groove Size, Stitch
Diameter, and Stitch Length are all related" (raising the diameter raises the other three).

## Prompts
"Select surface curves." -> (curve picked; labels "Start [Extend]" / "End [Extend]" at the curve
ends, a blue arrow along the surface normal at the middle; buttons Add Primary, Accept) -> "Modify
parameters, or select adjacent surfaces, then click Build." -> Build -> Update.

## Stitch and Seam Control (defaults; the prefs file stores lengths in cm, the window shows mm)
- Seam: Seam Type French; Seam Offset 10; Seam Depth 1; Seam Shape 1 (no unit); Seam Gap 0;
  Flip Surface Side off.
- Flow Control: Start Extend; End Extend.
- Bulge: Create Bulge A on, B on; Bulge Size 1.
- Groove: Create Groove A on, B on; Groove Size 2.
- Stitches: Create Stitch A on, B on; Stitch Diameter 1; Stitch Length 10; Stitch Spacing 1;
  Stitch Angle 0; Stitch Tautness 0.5; Quick Stitch on; Trim: Stitches on, Seams off; Add Jitter off.
- Control options: Trim Type Automatic; Auto Update off; Chain Select off; Create Metadata on;
  Create History on.
(prefs: mo_auto_stitch_seam_offset 1.0, seam_depth 0.1, bulge_size 0.1, groove_size 0.2,
stitch_diameter 0.1, stitch_length 1.0, stitch_spacing 0.1: cm.)

## Test: flat plate, straight seam, defaults
`70_panel_gap_plate.igs` (200 x 200 mm bicubic plate at x 1500..1700, y -1500..-1300, z 0). A CV
curve (1600,-1520,5) .. (1600,-1280,5) projected along z (Surface Edit > Project): curve on surface
along x = 1600. Stitch And Seam, pick it, Accept, Build.

Result: a group `autostitch` (history) with
- `seam` (side A, x < 1600) and `seam#2` (side B): one surface each, degree 5 x 5, spans 1 (along)
  x 15 (across), parameters U 0..20, V 0..0.5 (V = 0.5 is the seam line; isoparm `seam.V=0.5`).
  Boxes (CVs): seam x 1588..1600, seam#2 x 1600..1612, both y -1500..-1300 (Extend: the full plate
  length), z -1.0 .. 0.9724.
- `stitch` (A) and `stitch#2` (B): shells of 16 faces each (16 open edges, 16 boundaries: one
  trimmed surface per stitch). Boxes: x 1589.3562..1590.6702 / 1609.3298..1610.6438 (centre 9.9868
  from the seam, width 1.3139), y -1495.4077..-1304.5923 (190.8156), z -0.4201..0.8195.
- The plate is trimmed by the seam: a 24 mm gap between x 1588 and 1612 (seen after deleting the
  group; Untrim brings it back, its curves on surface COS #2 / #3 at the strip edges stay).
  The plate's own box and degree (3 x 3, 1 x 1) are unchanged.

Cross-section (Left view, measured from a screenshot at 76 px/mm, about +-0.02 mm), the two halves
mirror each other. d = distance from the seam line, z = height above the plate:
- d 0: z -1.0 (the seam depth), the two halves meet in a cusp (the profile comes in steeply).
- the profile rises out of the seam, crosses z 0 at d ~0.15, d 1: 0.48, d 2: 0.64,
  d 3.3: 0.73 (the top of the bulge), d 5: 0.67, d 7: 0.47, d 9: 0.18;
- groove around the stitch line: lowest z -0.06 at d ~10.2, back to z 0 at d ~10.8, flat (z 0) from
  d ~11 to the strip edge at d 12, where it meets the plate tangentially.
- stitch section: about 1.0 mm wide, its visible top at z ~0.66 .. 0.74 (flat on top), centre
  d 9.99.

Plan (Top view, 32.5 px/mm): stitches 0.99 mm wide, visible length 10.52 mm, pitch 12.0 mm (visible
gap 1.48 mm); the first stitch starts 4.72 mm (visible; 4.5923 by the box) from the plate edge; the
16 stitches are centred on the 200 mm seam: (200 - 15 x 12 - 10.8156) / 2 = 4.5922 at both ends.
Side (Back view): each stitch is a straight thread with a flat top (Tautness 0.5) whose ends bend
down into the groove.

## Test: Stitch Spacing 3 (other options default)
stitch: 14 faces, y -1496.4077..-1303.5923 (192.8155) = 13 x 14 + 10.8155: pitch 14 = Stitch Length
+ Stitch Spacing + Stitch Diameter (10 + 3 + 1); number of stitches = floor(length / pitch)
(200 / 12 -> 16, 200 / 14 -> 14), centred along the curve.

## Not measured then (see the 2027.1 section below)
Deck, Join, Baseball, None; Seam Shape, Seam Gap, Bulge / Groove sizes other than default; Flip
Surface Side; Default / Connect / Edge Align; Tautness, Angle, Jitter; curved seams; Add Primary.

## Surfcore v0.137.0 against these values
Same plate and curve, defaults: seams 5 x 5, 1 x 15 spans, x 88..100 / 100..112, section within 0.04 mm of
the Alias section above (rms 0.011; largest at the seam line, -1.0 against -0.96 read from the screenshot);
16 stitches per side, pitch 12, CV boxes from y 4.592 to 195.408 (as Alias); Stitch Spacing 3: 14 per side;
plate trimmed into two regions. Differences: Alias' seam CVs reach z 0.9724, Surfcore's 0.74 (the surfaces
agree, Alias' CV net overshoots more); the stitch's visible length 10.28 against 10.52; the stitch hull is
wider (circle CVs of the tube section). Checked in dev/smoke_test.py (t_stitch_seam_alias).

# Alias 2027.1 (2026-12-16): the rules behind the sections and the stitches

Thirteen flat plates with straight seams (60 mm), built through the Stitch and Seam Control window, the seam surfaces
and (after Shell Unstitch) the stitches read as CVs over the MCP. d = distance from the seam line, O Seam Offset,
D Seam Depth, B Bulge Size, G Groove Size, Dm Stitch Diameter, L Stitch Length, s = Seam Shape (below 0.1 acts as 0.1),
W the strip's width. Exact unless noted.

- **Width**: French O + G (also without the groove), Join O, Deck O on one side only, Baseball
  1.25 (L sin(angle) + Dm / 2). The plate is trimmed to +-W; Deck from 0 to O on its side only; None not at all.
- **Groove Size <= Seam Offset / 4**: lowering the offset lowers the groove, raising the groove raises the offset.
- **Base section (French, Join, Baseball)**, degree 5, one span, from the strip's edge to the seam: (W, 0), (0.6 W, 0),
  E = (0.2 W, 0), E + k (I - E), P + k (I - P), P = (0, -D); k = 0.942105 - 0.421053 s. I = (0, 0); for Baseball half of
  the foot of the altitude from (0, 0) onto P - E. No bulge and no groove: exactly these 6 CVs.
- **Bulge**: two knots inserted at arc length W / 3 and 2 W / 3 from the edge (0.333, 0.667), with the groove at W / 2 and
  3 W / 4; then + B on CVs 3 and 4 and + B / 2 on CV 5 (of 0 .. 7). Baseball: CV 5 not above the line from P along the
  seam's tangent.
- **Groove (French)**: the section cut (C0) at arc length G / 2 and 3 G / 2; the middle piece with two more knots (3 spans),
  its CVs 2 and 3 moved Dm / 8 down the normal at its middle. 20 CVs (18 without the bulge).
- **Deck**, degree 7, one surface, from the seam outwards (negative: over the other side): (0, -D), (-h, -D), (-h, T),
  (0, T), (5 / 14 O, T / 4), (8 / 14 O, 0), (11 / 14 O, 0), (O, 0). T: the fold's top at B (no bulge: 8 / 64.75 D);
  h: the fold reaches D + B past the seam at Seam Shape 1, times 1 + 1.115 (1 - s) (fitted, 0.003 mm). Groove: cut at
  +-0.502 G about d = O - G, the middle piece's CVs 3 and 4 moved Dm / 4. 22 CVs.
- **Stitch section**: Dm wide, H = Dm (1 - tautness / 2) high, degree 5, 3 spans, 8 CVs: across / Dm 0.0436, 0.2882, 0.6848,
  0.5203 (mirrored), height / H 0, 0.02145, 0.3583, 1.2406; open below (a gap of 0.087 Dm); its underside 0.048 H
  under the seam surface.
- **Stitch path (French, Deck, None)**: straight at 0.452 H above the seam surface, a parabola at each end down to
  -0.55 H at +-L / 2, the straight part reaching +-g L / 2 with g = 0.0966 + 0.966 tautness - 0.1632 tautness^2 (fit through
  0, 0.5, 1). It lies on the middle of the groove. Three C0 pieces of degree 5, 16 x 8 CVs; Quick Stitch off 3 spans
  per bend, 36 rows.
- **Rows**: pitch L + Spacing + Dm, floor(length / pitch), centred; a length of exactly five pitches (60 / 12) gives 4.
  Stitch Angle +-5 degrees here, stretching L to L / cos(angle). None: two rows at +-O on the plain surface. Deck: one row
  at d = O - G.
- **Baseball**: rows on both sides from the seam outwards in a V; the angle to the seam 30 .. 90 degrees (a stored 5 acts as
  30); across L sin(angle), along L cos(angle); one stitch every Stitch Spacing, floor((length - Dm) / Spacing), the last
  left out if its end passes the seam's end: 58 a side for L 10, Spacing 1 on 60 mm. Centre line of the one at 30 degrees
  (d, z): 0.2, -0.93 / 0.14, -0.25 / 0.92, 0.55 / 2.3, 0.89 / 3.3, 0.79 / 4.4, 0.54 / 4.9, -0.27.
- **Seam Gap** moves each half by Gap / 2 (Join, gap 1).

Surfcore v0.417.0 builds sections and rows from these rules: section CVs within 0.0004 mm of Alias' (French, Join, Baseball,
Deck; D 2, B 2, G 3 with O 12, O 6, s 0.5), stitches within 0.05 .. 0.15 mm (Tautness 0, 0.5, 1; L 5; Dm 0.5, 2; angle 5), Baseball's
within 0.25 mm (mean 0.06: the path over the bulge follows the section's offset here, Alias cuts the corner at the seam
differently). With Quick Stitch off 20 rows instead of 36. Flip Stitch (measured 2026-12-16) turns Baseball's V the other way along the seam, as built. Not measured: curved surfaces and seams, Stitch
Jitter, Flow Default / Connect / Edge Align, the stitch line without a groove.
