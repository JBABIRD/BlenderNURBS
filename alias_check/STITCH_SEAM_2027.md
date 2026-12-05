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

## Not measured
Deck, Join, Baseball, None; Seam Shape, Seam Gap, Bulge / Groove sizes other than default; Flip
Surface Side; Default / Connect / Edge Align; Tautness, Angle, Jitter; curved seams; Add Primary.

## Surfcore v0.137.0 against these values
Same plate and curve, defaults: seams 5 x 5, 1 x 15 spans, x 88..100 / 100..112, section within 0.04 mm of
the Alias section above (rms 0.011; largest at the seam line, -1.0 against -0.96 read from the screenshot);
16 stitches per side, pitch 12, CV boxes from y 4.592 to 195.408 (as Alias); Stitch Spacing 3: 14 per side;
plate trimmed into two regions. Differences: Alias' seam CVs reach z 0.9724, Surfcore's 0.74 (the surfaces
agree, Alias' CV net overshoots more); the stitch's visible length 10.28 against 10.52; the stitch hull is
wider (circle CVs of the tube section). Checked in dev/smoke_test.py (t_stitch_seam_alias).
