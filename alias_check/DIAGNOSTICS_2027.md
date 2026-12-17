# Alias 2027 diagnostics: option windows (read in Alias 2026-11-20)

Palette places:
- Locators > Measure: Distance, Angle, Radius, Diameter, Arc Length.
- Locators > Deviation: Closest Point, Deviation, Curve to Curve, Surface to Surface, Curve to Surface, Mesh to Surface, Object to Plane, Angular Deviation. Then Curve Curvature, Gap Check.
- Evaluate: Continuity > Surface Continuity / Curve Continuity, Highlights, Dynamic Section, Min/Max Curvature, Mass Properties, Check Model, Deviation Map, Contact Analysis, Dynamic Measurement, Pedestrian Protection.

## Curve to Curve Deviation (control window, opens with the tool)
Prompt: "Select a curve to measure from, or Shift+LMB to add a deviation locator to an active locator, or pick another locator."
- Length: True (default) / Projected
- Show Min. on, Show Max. on, Show Mean off, Show Comb on
- Modify Range: on; Start 0.0000, End 1.0000 (sliders)
- Control Options: Chain Select off; Connect (greyed) with G0 (default) / G1 / G2

## Surface to Surface Deviation Options / Curve to Surface Deviation Options
- Show Min. on, Show Max. on, Show Mean off, Show Comb on

## Angular Deviation Control
Prompt: "Select two connected edge sets for angular deviation measurement."
- Check Spacing By: Arc Length / # Per Span (default)
- Number Per Span 20
- Show Max. Labels on, Show Edge Labels (greyed, on), Show Comb on, Chain Select off
- Auto Scale on, Comb Scale 1.0000 (greyed while Auto Scale)
- Buttons: Undo All, Next

## Surface Continuity Options
- Find: G0 Positional / G1 Tangent / G2 Curvature (default G2)
- Check Spacing By: Arc Length / # Per Span (default)
- Locator Persistence on, Check Interior off, Show Max. Labels off, Show Edge Labels off, Show Comb off

## Dynamic Section Control
Prompt: "Select surfaces or meshes to examine."
- Sections: Number of Planes 1, Step Size 10.0000 (mm), Curvature Scale 1.0000, Curvature Samples 50, Persistent Sections off, Picked Plane None
- Visual Clip: Visual Clip off, Flip off, Clip Offset off / 100.0000, Persistent Visual Clip off
- Section Origin: Translate 0 0 0 (mm), Rotate 0 0 0 (deg)

## Curve to Curve Deviation: values (Alias 2027.1, UI + API, 2026-12-13)

Curves `dv_a` (180,-200,0) (210,-170,0) (250,-210,0) (290,-180,0) and `dv_b` (180,-190,5) (215,-160,8) (245,-195,2)
(290,-170,6), both cubic Bezier (knots 0 1), picked dv_a first (the curve measured from), then dv_b. The locator is an
`AlMinmaxLocator` ("MinMax_Deviation"); `minimum_distance()` / `maximum_distance()` give its values (cm), the mean
is only on the label.

- Alias set Modify Range Start to 0.0571 by itself (End 1). Typing 0 brought it back to 0.0571.
- After that: min 9.10343324 mm (the distance at dv_a t = 0.057124), max 13.04980504 (the common normal, exact
  13.04980506 at t 0.70248 / 0.71160), mean 12.0752.
- The first display (before Start was typed) showed min 9.05583532 (the distance of dv_b's start to dv_a) and mean
  12.1209. Not explained (no direction / range / sample count gives 12.1209).
- Rule found: the range is where the closest point on the other curve is inside it. The foot leaves dv_b's start at
  t = 0.056602; Alias' 0.057124 is a little further in (rule not found). The mean is over 41 points evenly by arc
  length over the range: 12.07527 with Alias' start, 12.07356 with 0.056602 (parameter-even points or other counts
  do not give 12.0752).

Surfcore v0.304.0: Curve to Curve with Modify Range on clamps Start / End to the feet range and takes the mean over
41 points by arc length (smoke test "Curve to Curve Alias": min 9.0972 / mean 12.0736 against Alias' 9.1034 /
12.0752, max 13.0498 exact).

## Curve to Surface / Surface to Surface: values (Alias 2027.1, UI + API, 2026-12-13)

- Curve to Surface: `cs_c` (175,-222,10) (215,-212,14) (255,-228,8) (295,-218,12) over the bicubic `dv_srf`
  (x 170 / 213 / 257 / 300, y -230 / -203 / -177 / -150, z rows -6 -4 -5 -7 / -3 4 2 -5 / -5 3 6 -2 / -8 -4 -3 -6):
  min 13.448919875, max 17.656962187 mm (AlMinmaxLocator). Surfcore's closest-point extremes agree (1e-14 / 3e-7).
- Surface to Surface: `ss_top` (x 175 / 215 / 255 / 295, y -225 / -200 / -180 / -155, z rows 12 15 14 11 /
  16 22 19 13 / 14 20 23 16 / 10 13 15 12) picked first, then `dv_srf`: min 16.463492732, max 17.943300384 mm.
  Surfcore: min 16.4634682 (2.5e-5 off: its sampling of the measured surface), max 17.9433004 (exact).
- Smoke test "Curve to Curve Alias" checks both (min 1e-4, max 1e-5).

## Surface Continuity: values (Alias 2027.1, UI + API, 2026-12-13)

Locators made by clicking the shared edge of two bicubic patches with Surface Continuity (default options); the
values read with `AlContinuityCheckerSurface(node).calculate()` and its boundaries' points (gap in cm, angle in
radians, kappa in 1/cm). The checker finds a boundary only after the UI made a locator on it.

- Points: 5 check points inside each span plus the ends (7 on a one-span edge), evenly in the edge's parameter
  (Construction Options' check points, prefs `mo_tol_checkpoints` 5; the option box has no count). With a gap the
  points of both surfaces are measured (13).
- Tolerances (the boundary's get_gap_tol / get_norm_tol / get_g2_tol): 0.01 mm, 0.1 deg (0.0017453 rad), 0.1;
  prefs `mo_tol_continuity_gap` 0.01, `mo_tol_continuity_angle` 0.1, `mo_tol_curvature` 0.1.
- G2 deviation = |k1 - k2| / (|k1| + |k2|) (normal curvatures across the edge; checked at 13 points, both signs).
  A pair with 0.0499 everywhere is marked G2 (green "C"), one with 0.1011 G1 (yellow "C"): the curvature tolerance
  is that ratio 0.1.
- The curvature across the edge is the normal curvature normal to the exact edge tangent on each surface
  (reproduced to 1e-6 relative; with the chord of neighbouring samples as tangent Surfcore was 0.14 % off at a
  corner).
- Gap: the distance to the closest point on the other surface (0.0014950 mm at v 1/6 on the gap pair: equal).
  Angle between the normals: equal within 2e-9 rad.

Test pairs (mm; y -440 / -427 / -413 / -400 with z + 0 / 2 / 1 / 0 per row, x steps 20): first surface from
x 480, z rows 20 / 25 / 28.5 / 30; second from x 540: gap pair z 30 + 0.003 j / 32 + 0.3 j / 31 - 0.6 j / 27
(G0: "T" yellow, max gap 0.009 mm, angle 0.0685 rad, G2 0.5255); G2 pair z 30 / 31.5 / 30.79 / 28 (G2 0.0499);
G1 pair z 30 / 31.5 / 30.55 / 28 (G2 0.1011).

Surfcore v0.305.0: Surface Continuity checks 7 points per span (was 20); the edge's tangent is the surface
derivative along the edge; the scene's Tangent / Curvature tolerances default to Alias' 0.1 deg / 10 % (were
0.01 deg / 0.5 %; they also decide the continuity reported by other tools). Smoke test "Surface Continuity Alias".
Not compared: Arc Length spacing, Check Interior, the labels' text.

## Curve Continuity: values (Alias 2027.1, UI, 2026-12-13)

Clicking where two curves meet (where surface edges meet there too Alias asks for the first and second curve):
one locator with the value of the first level that fails. `cc_ka` (780,-440,30) (800,-430,30) (820,-425,30)
(840,-424,30) with `cc_kb` (840,-424,30) (860,-422.9,30) (880,-424,30) (900,-428,30): label 0.286 (degrees,
pink: G1 fails; exact 0.2857). The same first curve with (840,-424,30) (860,-423,30) (880,-424,30) (900,-428,30)
(tangent, curvature 1 : 2): label 0.333 = |k1 - k2| / (|k1| + |k2|) (G2 fails). Surfcore gives the same numbers
(its label "0.2857 deg" / "curvature 33.333 %" shows all three measures); smoke test "Surface Continuity Alias".

## Mesh to Surface: values (Alias 2027.1, UI + API, 2026-12-13; rule found 2026-12-17, see the end of this section)

Mesh `mm_grid` made over the API (AlMesh.create): 5 x 5 vertices x 635 + 12.5 i, y -435 + 7.5 j,
z 45 + 3 sin(0.9 i + 0.4 j) + 0.5 i j (mm), two triangles per quad (i,j)(i+1,j)(i+1,j+1) / (i,j)(i+1,j+1)(i,j+1).
Surface `sc_s1`: bicubic Bezier, x 630 + 20 i, y -440 / -427 / -413 / -400, z rows 20 / 25 / 28.5 / 30 plus
0 / 2 / 1 / 0 per y row. Locators > Mesh to Surface, the mesh picked first, then the surface: an AlMinmaxLocator
(MinMax_Deviation#4), min 14.5158699, max 25.5540397 mm, whiskers at many points inside the triangles (not at the
vertices), the min / max arrows about 1.2 mm / 2.5 mm inside the mesh corners nearest / farthest from the surface.

Rules tried (min / max, mm): vertices to the closest surface point 13.3567 / 25.6731 (Surfcore's rule); along z
13.4656 / 26.4052; along the vertex normals 13.9940 / 26.1279; surface samples to the closest mesh point 13.3763 /
28.8778; surface-normal rays to the mesh 13.4144 / 25.5806; triangle centroids 14.7733 / 24.8202; edge midpoints
13.6209 / 25.3387; one inset from the corners does not give both (max needs 0.045 of the quad, min 0.275); the
mesh points under Alias' arrows give 13.757 / 25.246. Not matched then; Surfcore unchanged (vertices, closest point).

The rule (2026-12-17). Test: one triangle (0,0,10) (30,0,10) (0,30,16) over the plane z 0, x and y -50 .. 100; then six plates of other sizes under the triangle
(0,0,10) (60,0,17.8) (0,60,22), plates centred at (23,21).

   - The surface gets a grid of sample points, evenly spaced by ARC LENGTH along u and along v (a flat plate with uneven CVs gives the same points as an even one).
     The shorter direction has 20 intervals, the longer one int(20 x short / long) (yes, fewer for the longer one). Measured: 150 x 150 mm 20 x 20; 300 x 100 6 x 20;
     100 x 300 20 x 6; 100 x 130 20 x 15; 170 x 100 11 x 20; 100 x 140 20 x 14; 137 x 100 14 x 20.
   - From each sample the closest point on the mesh. Samples whose closest point lies on the mesh's BORDER are left out (they have no whisker and do not count).
   - min / max are the smallest / largest of these distances; the arrows stand at them, the whiskers run from the sample to the closest mesh point.
   Your triangle: min 10.2961, max 14.7087 (10 whiskers; feet on the plane at x, y = 2.5 / 10 / 17.5 / 25; mean not shown by the tool, over the 10 samples it is 11.7670). Sample (2.5,2.5) is the min,
   (2.5,25) the max. Size x 2: 20.5922 / 29.4174, the same samples.
   Check with the old case (mm_grid, sc_s1; lengths 60.90 x 40.09): 13 x 20 gives 14.51623 / 25.55402, Alias 14.51587 / 25.55404.
   One exception: a curved surface 158.57 x 150 mm (x -50/0/50/100, z -20/10/10/-20) has 18 x 19 (8.3865 / 12.6923, reproduced to 1e-4): the short side 19 instead of 20, probably 20 cut off
   after rounding. Not tested: several spans, trimmed surfaces.

## Edge cases: cusps, folds, nearly flat surfaces (Alias 2027.1, 2026-12-17)

Questions and geometry: 1 curve (0,0,0) (10,0,0) (20,0,0) (30,0,0) with (30,0,0) (20,0,0) (10,0,5) (5,0,9); 2 plane x 0 .. 100 with a surface going back over it from its edge x 100 (x 100 / 67 / 33 / 0, z 0 / 0 / 0 / 20);
3 flat bicubic patch with one whose rows have z 0 / 0 / 1e-6 / 0 over 100 mm.

1. Curve Continuity on the cusp: tangent, then G2 fails: the pink label is 1.0 = |k1 - k2| / (|k1| + |k2|) with k1 = 0, not 180. Alias counts the tangent LINES only, as Surfcore.
2. Folded planes: green C, "Surfaces are curvature continuous." The fold is not noticed.
3. 1e-6 mm: green C, curvature continuous. The limit: a curvature below 1e-6 per mm (1e-5 per cm, radius 1 km) counts as 0, each side for itself, BEFORE the ratio. Measured
   with rows z 0 / 0 / z / 0 on 100 mm (k = 6 z / 100^2, flat partner): z 0.0015 and 0.0016 mm (k 0.90e-6, 0.96e-6) G2; 0.0017 (1.02e-6), 0.0018, 0.0025, 0.004, 0.006, 0.008, 0.01 not G2
   (G1). Both sides curved: k -0.72e-6 / +0.72e-6 G2 (ratio would be 1); 0.96e-6 / 0.54e-6 G2 (ratio 0.28); 0.90e-6 / 1.5e-6 not (0.25); 0.90e-6 / 1.07e-6 not, though the plain
   ratio would be 0.086 < 0.1: so the smaller one was set to 0.
