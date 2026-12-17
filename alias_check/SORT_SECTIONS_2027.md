# Sort Sections (Curve Edit > Modify; Alias 2027.1, measured 2026-12-16)

Input: only curves marked as section data. Alias ships a plug-in that marks them: Utilities > Plug-in Manager >
Modeling > crvToSection (off by default), tool "+Curve to Section Data" (Curve Edit > Modify): pick degree 1 curves ("Select degree
one curves to be converted to section data."), Go, "Conversion Complete."; converted in place and unpicked, the Object Lister shows a
red section icon. An ordinary curve in the pick is ignored by Sort Sections without a message and stays on its layer.

Sort Sections has no option box. Run on the picked sections it moves each to one of the layers X_sections (red),
Y_sections (green), Z_sections (blue), Other_sections (dark purple), unpicks everything and goes back to Pick > Object without a
message. Only the layers that get a curve are made (one Z curve alone: only Z_sections); existing layers with the name are used.

Rule (178 curves, recomputed from the rule: all 178 on the layer Alias chose):
- n = normal of the best-fit plane through the CVs (least squares, smallest principal axis; the normal of the first three CVs and the sum
  of cross products do not fit).
- |n . X|, |n . Y| or |n . Z| > 0.99996 (0.512 degrees; 0.510 is sorted, 0.515 is not, in three tilt directions, at 80 and 800 mm
  size) puts the curve on that axis' layer, else Other_sections. X_sections: curves in a plane of constant x.
- Flatness is not looked at: a square whose corners lie +-5 mm off its plane alternately (normal exactly X) goes to X_sections.
- Straight lines (no plane): n = direction x the axis of the direction's smallest component, the first of equal ones (X, Y, Z):
  a line along X goes to Z_sections, along Y to Z_sections, along Z to Y_sections; (0, 30, 40) in a plane of constant x goes to
  Other_sections (5 lines).

Not measured: section data read from a scan file.
