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
