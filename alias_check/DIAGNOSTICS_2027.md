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
