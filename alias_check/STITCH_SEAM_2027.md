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

- **Width**: French O + G, without the groove O + Dm with stitches and O without (corrected
  2026-12-17, see the last section), Join O, Deck O on one side only, Baseball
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
differently). With Quick Stitch off 20 rows instead of 36. Flip Stitch (measured 2026-12-16) turns Baseball's V the other way along the seam, as built. Not measured here: Stitch
Jitter, the stitch line without a groove. Curved surfaces and seams and the Flow options: next section.

# Alias 2027.1 (2026-12-16): curved surfaces and curved seams

Twelve bicubic surfaces of 80 x 100 mm (flat, bent along the seam, bent across it, doubly curved), straight and curved
seams, built through the window; surfaces, seams and all CVs read over the API are in `stitch_seam_2027.json`. W, O, D, B, G,
Dm as above. c = a point of the seam line, n = the surface's normal there, T = the seam's tangent.

- **Plane**: every section lies in the plane across the seam at c (within the accuracy of Alias' fit along the seam).
- **Strip's edges**: the surface's points in that plane at the straight distance W from c (0.0000 mm on the surface bent
  across), not along the surface and not along the normal of c.
- **Base (French, Join, Baseball)**: 6 CVs per side as on a flat plate, but b0 = the edge, b1 = b0 + 0.8 W^2 / |b0A - b0B|
  along the surface's tangent at the edge, and E so that the curve through both sides' b0, b1, E passes c with the speed 2 W
  along the surface. The corner I is the middle of both sides' 1.5 E - 0.5 b1; the seam's bottom P = I - D n. (So the bottom
  is not D under the surface: on a surface bent 18 mm over 80 mm it is 0.67 under it.) Then k as before.
- **Bulge**: along the normal at the strip's edge, not at the seam. **Groove**: along the section's own normal. **Knots**: at
  the same arc lengths as on a flat plate.
- **Deck**: the first four CVs stand on n and the side direction at c exactly as on the flat plate; the last four follow the
  surface inwards from the strip's edge (1.5 O per V, position to third derivative), + T / 4 on the fifth. Flow: the strip's
  ends are judged on its own side only.
- **Seam Gap** (2, Join): the edges at W + Gap / 2 from c, the bottoms Gap / 2 to either side.
- **Flow Extend**: the strip goes on until its last corner has reached the surface's edge, the ends square to the seam.
  **Default**: the ends are drawn back until both corners lie on the surface. **Connect** and **Edge align** gave the same
  surfaces here: all of the end lies on the surface's edge. A seam that ends inside the surface is continued straight up to
  the edge; the last part outside the surface is bent in Alias (up to 2.6 mm sideways), not copied.
- **Along the seam**: degree 5. Spans: 1 (straight or plain bent), 2 (curved seam, flat), 5 and 9 (doubly curved, Join and
  French), 15 (seam ending inside). Alias' fit is loose: on the flat plate with the curved seam its strip is 9.89 .. 10.10 wide
  instead of 10. Alias' way to choose these knots was not found.
  Checked 2026-12-16 (v0.422.0): it is not Profile's and Curve Offset's rule (a Greville point on the largest
  deviation) but halving. Seam 4 halves the whole range (to 1e-6), 12 halves it and then the second half; in 8 every second
  break is the middle of its neighbours to 1e-6 (8 coarse spans, all but the last one halved), in 3 the breaks 0.4173 and
  1.4976 are. The coarse breaks of 3 and 8 are uneven, also in arc length (8.5 .. 11.2 mm in seam 8); where they come
  from is open. Read over
  the API (2026-12-16): the seam's curve on surface is cubic pieces and its breaks are not the seam's: seam 3: 2.6123, 5.2674,
  6.3562, 7.7181 of 10.4536; seam 8: 1.4294, 2.7619, 3.4287, 4.3247 of 6.2471 (cm). Along the seam line of the result the
  coarse breaks lie at 0.1252, 0.2467, 0.5003, 0.7491 of the length in seam 3 and at 0.131, 0.267, 0.394, 0.501, 0.620,
  0.740, 0.878 in seam 8: near eighths, so halving in something close to length, but up to 2.4 mm off; the measure is
  not found and nothing was built. The API has no Stitch And Seam (AlToolStitch joins surfaces to a shell), so the rest needs the mouse:
  1. Surfaces 8 and 3 again with their seam curves, Preferences > Construction Options: position tolerance 0.1, then 0.01 mm.
  2. Stitch And Seam, seam type Join as for seam 4, the other options default; pick the seam, Build.
  3. Read `real_u_knot_vector()` of seam and seam#2 at both tolerances: a break kept at both is a coarse one, and the
     order in which they come shows what is halved. 4. The same with surface 8's curve straight: the halves are then exact.
- **Stitches**: pitch, number and centring count along each side's own stitch line (doubly curved: 114.6 and 115.9 mm long,
  9 stitches each; Alias' side B lacks the first one, the other eight sit at the places of nine). Deck turns Stitch Angle the
  other way round than French.

Surfcore builds from these rules. Distance between Alias' seam surfaces and Surfcore's, both ways, the
larger one (41 x 60 points each, mm; the large values before are mostly strips ending in other places):

| surface, seam | type | before max / rms | now max / rms |
|---|---|---|---|
| 1: bent along the seam, straight | Join | 0.030 / 0.009 | 0.030 / 0.009 |
| 2: bent across, straight | Join | 0.327 / 0.137 | 0.005 / 0.002 |
| 3: doubly curved, curved seam | French | 7.26 / 1.48 | 0.237 / 0.034 |
| 4: flat, curved seam | Join | 5.74 / 1.12 | 0.105 / 0.032 |
| 5: flat, curved seam, Default | Join | 4.16 / 0.78 | 0.100 / 0.034 |
| 6: flat, curved seam, Connect | Join | 4.30 / 0.30 | 0.133 / 0.033 |
| 8: flat, seam ending inside | French | 15.3 / 3.39 | 2.65 / 0.365 (middle half 0.048) |
| 9: bent across, Seam Gap 2 | Join | 0.317 / 0.131 | 0.021 / 0.009 |
| 10: bent across | Baseball | 0.154 / 0.052 | 0.004 / 0.003 |
| 11: bent across | Deck | 0.102 / 0.029 | 0.003 / 0.001 |
| 12: bent across, curved seam | Deck | 5.14 / 0.83 | 0.045 / 0.009 |

The rest is mostly Alias' loose fit along the seam; the sections themselves agree within 0.005 mm where the seam is straight.
Stitches (CV rows of four shells): rms 0.06 .. 0.10 mm, as on the flat plate. Surfcore's span counts along differ (fewest
spans within the position tolerance). Seam Gap on the bent surface: 0.02 mm (Alias' base there is not exactly this one).
Not compared: Baseball's stitches on curved surfaces, None on curved surfaces, Trim Type other than Automatic, Add Primary,
Stitch Jitter, Flip Surface Side on curved surfaces, Connect / Edge Align with surface edges that are not straight.

# Surfcore's own rules where Alias is not measured (2026-12-16, night)

Built from geometry, not compared with Alias (requests for measurements are out):
- **Neighbouring surfaces (Alias' Add Primary)**: picked beside the curve on surface. A point of the strip lies on the nearest of the surfaces;
  past the edges of all of them on the nearest one extended. The strip is trimmed out of each. Exact on a test part: the strip's edge at
  Seam Offset from the seam on a neighbour that bends down.
- **Strip past the surface's edge**: the surface is cut up to its border (before: not trimmed at all, without a message).
- **Trimmed surfaces**: Flow Extend, Default, Connect and Edge Align take the trimmed edges for the surface's edges (before: the edges of
  the untrimmed surface, so a seam ran on past a trimmed panel).
- **Curves that run on into each other** (Chain Select, or all picked; also one on each of several surfaces): one seam along them. Before,
  each had its own seam, and Flow Extend ran both on to the surface's edges, one over the other.
- **Closed curves**: the seam closes, no ends.
- **Several seams in one surface**: when the first one's history runs, the later ones' cuts are made again.
- A curve that lies beside the surface is refused with a message (before: a seam along the surface's edge).

# Alias 2027.1 (2026-12-17): Add Primary, None and Baseball on a curved surface, trims, jitter

CV data: `stitch_seam_more_2027.json`. P1 = flat plate x -40 .. 40, y 0 .. 100; P2 the same bent across, h = (0,18,18,0); S = seam at
x 10, C = seam with the CVs x -6, 8, -8, 4.

1. Add Primary.
   (a) Without it: nothing is built, message "Building of the stitches failed. Check the seam direction." The same with the stitches off on
   one side and on both sides (so it is the strip that does not fit on the plate, not the stitches).
   (b) With the second plate: one `seam` per side as usual, 6 x 20 CVs, the same as on one plate (x 22 .. 34 and 34 .. 46, z to 0.0001),
   so side B runs on over the neighbour. Both plates are trimmed: plate 1 at x 22 only (u 0.775; what is right of it is gone, up to its
   edge x 40), plate 2 at x 46 (u 0.075). 8 stitches a side.
   (c) Plate 2 bent down: same build, the section follows the rules for curved surfaces (edge B at x 45.9991, z -0.1440, u 0.074989 of plate 2:
   straight distance 12.000 from the middle). The bottom is at x 34.0023, z -0.9566, both sides meet there. Trims as in (b).
2. P2, None: 8 stitches a side, on the plain surface at the straight distance 10 from the seam's point (x 0.036 and 19.70 for the seam at
   x 10), y 2.439 .. 13.561 (CV box), pitch 12, angle 0. No trim, no seam surface.
3. P2, C, Baseball (Angle 5, Length 10, Spacing 1): side A 96, side B 97 stitches (the plate is 80 x 100; the seam surfaces, Extend, run from
   y -6 .. 105 in their CVs). Degree 5 x 5, 11 rows x 8 CVs (two C0 pieces along). Foot pitch about 1 (A 0.989 .. 1.014, B 0.936 .. 1.051 as
   the feet at the outer side fan out or close in the bend). The stitches run in the extended part too: the first feet lie at y -2.8 / -1.9.
   Seams 8 x 8 CVs, 3 spans along: breaks at 0, 1/2, 3/4, 1 of the parameter range (halved, then the second half again). Plate trimmed
   between them (one region taken out).
4. Groove off: the stitch line stays at 10.0 (middle of the stitch 9.997), the foot at z -0.41 / -0.385, 0.023 under the plate at the middle of the section's
   two lower ends (with the groove: -0.47 and -0.092, so the stitch sits 0.07 higher). **The strip is narrower: W = Seam Offset + Stitch Diameter = 11**, not
   O + G. Checked with three builds on a flat plate: stitches off W = 10.0, Diameter 1 W = 11.0, Diameter 2 W = 12.0. (STITCH_SEAM_2027.md said O + G also
   without the groove: that was with Diameter 2 or is wrong; corrected there.) 8 CVs across as Join.
   This build had Stitch Angle 5 (the value stays from Baseball): angle 4.993 degrees, both sides the same way round (x rises with y on A and B).
5. Trim Type. Curves On Surface: same seam and stitches, the plate is not trimmed and gets two curves on surface at the strip's edges
   (u 0.475 and 0.775 = x -2 and 22). Off: same seam, nothing is added to the plate.
6. Two seams at once: not possible. The second pick replaces the first one, message "One or more curves were not connected end to end"; only the seam
   x 20 was built, one group. Several picks are only for curves that join.
7. Jitter: the field ends at 1 (10 becomes 1), slider 0 .. 1. Angles at 1, along y, in degrees:
   A 0, 4.2889, 0.2256, -2.1817, -1.0987, -0.4209, 0.1523, 0; B 0, 0.1523, 1.3470, 1.4303, -2.8143, -0.6662, -2.4742, 0.
   The first and the last stitch stay straight. The stitches turn about their middle, pitch unchanged. Undo All, pick again, Build gave exactly
   the same angles: fixed pseudo-random numbers. The generator was not found (tried: C's rand() and a Mersenne twister with seeds to 20000 and 3000); 12
   values up to 4.3 fit a range of +-5 degrees x Jitter.
8. Chain Select on, seam in two curves: one click takes both, one seam surface per side over the whole length (1 span along, same 120 CVs as
   with one curve), one group. The plate keeps both curves.
9. Trimmed plates: the seam runs to the TRIMMED edges. y 10 .. 80: strip y 9.98 .. 80.02 (0.02 past each edge), trims at x -2 and 22
   from y 10 to 80. Slanted y = 70 + 0.3 x: the strip ends square to the seam at y 76.6 = the trim line at its outer corner x 22, both sides the same
   (the corner at x -2 stands 7.2 past the line); at the plate's own edge y 0 exactly. The plate is trimmed at x -2 up to y 69.4 and at x 22 up to y 76.6.

## Surfcore against these (2026-12-17, CVs and distances to Alias' surfaces in stitch_seam_more_2027.json)
- Add Primary, flat and bent neighbour: seams within 0.0005 mm, stitches 0.004. No groove: seams exact, stitches 0.011. None on the bent surface: 0.004.
- **Base section on curved surfaces, corrected**: the third CV E of each side is the one that gives the section the surface's own curvature at the strip's edge
  (E = 2 b1 - b0 + s^2 X'' / 20, s = 5 |b1 - b0|, X'' the second derivative of the surface's path across the seam by the straight distance from c). The rule above ("so
  that the curve through both sides' CVs passes c") gives the same where the surface bends alike on both sides, but is 0.09 mm off on 1 (c), where the new one is 0.0005;
  on the twelve older parts both are equally good (within 0.002 mm of each other).
- Baseball on the bent surface with the curved seam: Flow Extend now stops where the strip's own corner (6.875 wide) reaches the plate's edge, not a corner at Seam Offset:
  seams 0.02 / 0.04 mm (before: ends up to 1.8 mm further). The stitches run straight at their angle to the seam's tangent at the foot, not along the bend of the seam:
  0.2 - 0.3 mm from Alias' with the feet in the same places (before 0.8 - 1.1).
- Open: which of Baseball's stitches Alias leaves out near the plate's edges. The feet stand at (length - Dm - n Spacing) / 2 + i Spacing on the extended seam (107.35 mm): side A
  i = 0 .. 95, side B i = 1 .. 97; Surfcore builds 105 a side. B ends where the stitch's end leaves the plate; A goes on 1.2 mm past it; why B lacks the first is not known.
- Jitter: 0 .. 1, up to 5 degrees either way, the first and the last stitch straight, turned about the middle; the numbers are not Alias'.
- Different on purpose: a strip that does not fit on the plate is built past its edge and the plate cut up to its border (Alias builds nothing: "Building of the stitches
  failed"); several seams picked at once are built one after another (Alias takes only curves that join).
- Not measured: an uneven groove (A on, B off), Deck and Join with Add Primary.
