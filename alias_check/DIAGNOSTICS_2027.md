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

## Mesh to Surface: values (Alias 2027.1, UI + API, 2026-12-13): rule open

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
mesh points under Alias' arrows give 13.757 / 25.246. Not matched; Surfcore unchanged (vertices, closest point).
